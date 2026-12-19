package com.cnyyield.controller;

import com.cnyyield.common.ApiResponse;
import com.cnyyield.mapper.RegistryMapper;
import com.cnyyield.service.CurveService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

/** 前端只读 API（概要设计 5.1，公开部分）。 */
@RestController
@RequiredArgsConstructor
public class ApiController {

    private final CurveService curveService;
    private final RegistryMapper registryMapper;
    private final com.cnyyield.service.ExperimentService experimentService;

    @GetMapping("/api/maturities")
    public ApiResponse<List<Map<String, Object>>> maturities() {
        return ApiResponse.ok(curveService.maturities());
    }

    @GetMapping("/api/curve/daily")
    public ApiResponse<List<Map<String, Object>>> curveDaily(
            @RequestParam String maturity,
            @RequestParam(required = false) String from,
            @RequestParam(required = false) String to) {
        return ApiResponse.ok(curveService.curveDaily(maturity, from, to));
    }

    @GetMapping("/api/curve/shape")
    public ApiResponse<List<Map<String, Object>>> curveShape(
            @RequestParam(required = false) String from,
            @RequestParam(required = false) String to) {
        return ApiResponse.ok(curveService.shape(from, to));
    }

    @GetMapping("/api/analysis/correlation")
    public ApiResponse<Map<String, Object>> correlation(@RequestParam(defaultValue = "60") int window) {
        return ApiResponse.ok(curveService.correlation(Math.max(10, Math.min(window, 500))));
    }

    @GetMapping("/api/analysis/ranking")
    public ApiResponse<List<Map<String, Object>>> ranking(@RequestParam(defaultValue = "5") int window) {
        return ApiResponse.ok(curveService.ranking(Math.max(1, Math.min(window, 60))));
    }

    @GetMapping("/api/curve/snapshot")
    public ApiResponse<Map<String, Object>> snapshot() {
        Map<String, Object> out = new java.util.HashMap<>();
        out.put("latest", curveService.latestSnapshot());
        out.put("meta", curveService.dataMeta());
        return ApiResponse.ok(out);
    }

    @GetMapping("/api/models")
    public ApiResponse<List<Map<String, Object>>> models() {
        return ApiResponse.ok(registryMapper.selectModels());
    }

    @GetMapping("/api/experiments")
    public ApiResponse<List<Map<String, Object>>> experiments() {
        return ApiResponse.ok(registryMapper.selectExperiments());
    }

    @GetMapping("/api/experiments/{expId}")
    public ApiResponse<Map<String, Object>> experiment(@org.springframework.web.bind.annotation.PathVariable long expId) {
        return ApiResponse.ok(experimentService.experiment(expId));
    }

    @GetMapping("/api/experiments/{expId}/dm-matrix")
    public ApiResponse<Map<String, Object>> dmMatrix(@org.springframework.web.bind.annotation.PathVariable long expId) {
        return ApiResponse.ok(experimentService.dmMatrix(expId));
    }
}
