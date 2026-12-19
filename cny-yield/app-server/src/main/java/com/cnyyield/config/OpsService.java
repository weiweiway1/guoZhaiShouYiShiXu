package com.cnyyield.config;

import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

import java.time.Duration;
import java.util.Map;

/** 运维服务（概要设计 3.3 admin）：pipeline/model-service 调用 + 每日 17:00 定时调度（UC-5）。 */
@Slf4j
@Component
public class OpsService {

    private final RestClient pipelineClient;
    private final RestClient modelServiceClient;

    private final com.cnyyield.service.PredictService predictService;

    public OpsService(com.cnyyield.service.PredictService predictService,
                      @Value("${app.pipeline-base-url}") String pipelineUrl,
                      @Value("${app.model-service-base-url}") String modelUrl) {
        this.predictService = predictService;
        SimpleClientHttpRequestFactory pf = new SimpleClientHttpRequestFactory();
        pf.setConnectTimeout(Duration.ofSeconds(2));
        pf.setReadTimeout(Duration.ofSeconds(10));
        this.pipelineClient = RestClient.builder().baseUrl(pipelineUrl).requestFactory(pf).build();

        SimpleClientHttpRequestFactory mf = new SimpleClientHttpRequestFactory();
        mf.setConnectTimeout(Duration.ofSeconds(2));
        mf.setReadTimeout(Duration.ofSeconds(200)); // reload 触发全量重拟合，耗时较长
        this.modelServiceClient = RestClient.builder().baseUrl(modelUrl).requestFactory(mf).build();
    }

    /** 触发数据更新链（回补→分析重算→推理重载→缓存清理），后台执行立即返回。 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> triggerDataUpdate() {
        Map<String, Object> resp = pipelineClient.post()
                .uri("/jobs/update")
                .body(Map.of())
                .retrieve()
                .body(Map.class);
        return resp == null ? Map.of() : resp;
    }

    /** 模型上下线后热加载（FR-6.2）。异步执行：注册中心状态变更为准，
     热加载最终一致（长耗时全量重拟合不阻塞管理操作响应）。 */
    public void reloadModelServiceAsync() {
        java.util.concurrent.CompletableFuture.runAsync(() -> {
            try {
                Map<String, Object> resp = modelServiceClient.post()
                        .uri("/internal/reload")
                        .body(Map.of())
                        .retrieve()
                        .body(Map.class);
                predictService.invalidateAll();
                log.info("已调用模型重载接口: {}", resp);
            } catch (Exception e) {
                log.warn("model-service reload 失败（服务重启后生效）: {}", e.getMessage());
            }
        });
    }

    /** 每日 17:00（东八区，工作日）触发数据更新链——中债曲线日终发布后。 */
    @Scheduled(cron = "0 0 17 * * MON-FRI", zone = "Asia/Shanghai")
    public void dailyUpdate() {
        try {
            log.info("[定时调度] 触发每日数据更新链（17:00 工作日）");
            triggerDataUpdate();
        } catch (Exception e) { // 单点失败不扩散，保留上一交易日数据（UC-5 扩展流 1a）
            log.error("[定时调度] 数据更新触发失败: {}", e.getMessage());
        }
    }
}
