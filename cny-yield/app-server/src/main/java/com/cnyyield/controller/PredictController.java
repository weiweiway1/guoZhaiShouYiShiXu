package com.cnyyield.controller;

import com.cnyyield.common.ApiResponse;
import com.cnyyield.service.PredictService;
import lombok.Data;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

/** 预测与缓存 API（UC-2）。注：鉴权（FR-6.1，Should）暂未实现，演示期开放。 */
@RestController
@RequestMapping("/api")
@RequiredArgsConstructor
public class PredictController {

    private final PredictService predictService;

    @Data
    public static class PredictRequest {
        private String maturity_code;
        private String model_id;
        private Integer horizon;
    }

    @PostMapping("/predict")
    public ApiResponse<Map<String, Object>> predict(@RequestBody PredictRequest req) {
        if (req.getMaturity_code() == null || req.getModel_id() == null || req.getHorizon() == null) {
            throw new IllegalArgumentException("maturity_code / model_id / horizon 均为必填");
        }
        if (req.getHorizon() != 1 && req.getHorizon() != 5 && req.getHorizon() != 10) {
            throw new IllegalArgumentException("horizon ∈ {1,5,10}");
        }
        return ApiResponse.ok(predictService.predict(req.getMaturity_code(), req.getModel_id(), req.getHorizon()));
    }
}
