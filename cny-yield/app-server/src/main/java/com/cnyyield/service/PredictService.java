package com.cnyyield.service;

import com.cnyyield.mapper.PredictionMapper;
import com.cnyyield.mapper.RegistryMapper;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Service;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;

import java.time.Duration;
import java.util.HashMap;
import java.util.Map;

/** 预测编排（概要设计 6.1）：Redis 缓存 → 未命中调 model-service → 写缓存与结果表。

 降级（FR-3.7）：model-service 超时/失败 → 返回最近一次成功预测 + degraded 标注，
 禁止旧数据装新预测（响应携带 as_of_date 供前端标注数据日期）。
 */
@Slf4j
@Service
public class PredictService {

    private final StringRedisTemplate redis;
    private final RegistryMapper registryMapper;
    private final PredictionMapper predictionMapper;
    private final ObjectMapper objectMapper;
    private final RestClient modelServiceClient;

    public PredictService(StringRedisTemplate redis,
                          RegistryMapper registryMapper,
                          PredictionMapper predictionMapper,
                          ObjectMapper objectMapper,
                          @Value("${app.model-service-base-url}") String baseUrl) {
        this.redis = redis;
        this.registryMapper = registryMapper;
        this.predictionMapper = predictionMapper;
        this.objectMapper = objectMapper;
        SimpleClientHttpRequestFactory f = new SimpleClientHttpRequestFactory();
        f.setConnectTimeout(Duration.ofSeconds(1));
        f.setReadTimeout(Duration.ofSeconds(2)); // 推理超时 2s（概要设计 7）
        this.modelServiceClient = RestClient.builder()
                .baseUrl(baseUrl)
                .requestFactory(f)
                .build();
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> predict(String maturity, String model, int horizon) {
        requireActive(model);
        String key = cacheKey(maturity, model, horizon);

        // 1) 缓存命中（数据更新任务统一重建，保留 24 小时）
        String cached = null;
        try {
            if (key != null) cached = redis.opsForValue().get(key);
        } catch (org.springframework.dao.DataAccessException e) {
            log.warn("预测缓存读取失败，改用即时推理: {}", e.getMessage());
        }
        if (cached != null) {
            try {
                Map<String, Object> data = objectMapper.readValue(cached, Map.class);
                data.put("from_cache", true);
                data.put("degraded", false);
                return data;
            } catch (Exception e) {
                log.warn("缓存反序列化失败，走即时推理: {}", e.getMessage());
            }
        }

        // 2) 即时推理（失败 1 次重试，幂等）
        RuntimeException lastError = null;
        for (int attempt = 0; attempt < 2; attempt++) {
            try {
                Map<String, Object> resp = modelServiceClient.post()
                        .uri("/internal/predict")
                        .body(Map.of("maturity_code", maturity, "model_id", model, "horizon", horizon))
                        .retrieve()
                        .body(Map.class);
                Map<String, Object> data = (Map<String, Object>) resp.get("data");
                if (data == null) throw new IllegalStateException("model-service 响应缺少 data");
                data.put("from_cache", false);
                data.put("degraded", false);
                persist(key, data, maturity, model, horizon);
                return data;
            } catch (ResourceAccessException | org.springframework.web.client.HttpServerErrorException e) {
                lastError = e; // 网络/超时 → 重试
                log.warn("model-service 调用失败(第{}次): {}", attempt + 1, e.getMessage());
            }
        }

        // 3) 降级：最近一次成功结果 + 显式标注
        Map<String, Object> last = registryMapper.selectLatestPrediction(maturity, model, horizon);
        if (last != null) {
            last.put("from_cache", false);
            last.put("degraded", true);
            last.put("degraded_reason", "推理服务不可用，返回最近一次成功预测");
            return last;
        }
        throw new IllegalStateException("推理服务不可用且无历史预测: " + lastError);
    }

    private void persist(String key, Map<String, Object> data, String maturity, String model, int horizon) {
        try {
            if (key != null) redis.opsForValue().set(key, objectMapper.writeValueAsString(data), Duration.ofHours(24));
        } catch (Exception e) {
            log.warn("缓存写入失败: {}", e.getMessage());
        }
        try {
            predictionMapper.upsertPrediction(maturity, model, horizon,
                    String.valueOf(data.get("as_of_date")),
                    ((Number) data.get("ytm_pred")).doubleValue(),
                    data.get("interval_low") == null ? null : ((Number) data.get("interval_low")).doubleValue(),
                    data.get("interval_high") == null ? null : ((Number) data.get("interval_high")).doubleValue());
        } catch (Exception e) {
            log.warn("prediction_result 落库失败: {}", e.getMessage());
        }
    }

    /** 批量刷新后的缓存失效（供数据更新链路调用，FR-5.2）。 */
    public void invalidate(String maturity, String model, int horizon) {
        String key = cacheKey(maturity, model, horizon);
        if (key != null) redis.delete(key);
    }

    private void requireActive(String model) {
        if (registryMapper.activeCount(model) == 0) {
            throw new IllegalArgumentException("模型不存在或未上线");
        }
    }

    // 与 pipeline.jobs 共用版本号。旧请求只能写入旧版本，避免更新后的缓存被回填。
    private static final String PREFIX = "pred:cnyyield:v2:";
    public void invalidateAll() {
        try {
            redis.opsForValue().increment(PREFIX + "epoch");
        } catch (org.springframework.dao.DataAccessException e) {
            log.warn("预测缓存版本切换失败: {}", e.getMessage());
        }
    }

    private String cacheKey(String asset, String model, int horizon) {
        try {
            String epoch = redis.opsForValue().get(PREFIX + "epoch");
            return PREFIX + (epoch == null ? "0" : epoch) + ":" + asset + ":" + model + ":" + horizon;
        } catch (org.springframework.dao.DataAccessException e) {
            log.warn("预测缓存不可用: {}", e.getMessage());
            return null;
        }
    }
}
