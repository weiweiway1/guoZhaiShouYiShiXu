package com.cnyyield.service;

import com.cnyyield.mapper.CurveMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** 曲线与分析聚合查询（M2 展示侧）。 */
@Service
@RequiredArgsConstructor
public class CurveService {

    private static final DateTimeFormatter D = DateTimeFormatter.ISO_LOCAL_DATE;

    private final CurveMapper curveMapper;

    public List<Map<String, Object>> maturities() {
        return curveMapper.selectMaturities();
    }

    public Map<String, Object> dataMeta() {
        return curveMapper.selectDataMeta();
    }

    public List<Map<String, Object>> curveDaily(String maturity, String from, String to) {
        String maxDate = String.valueOf(curveMapper.selectDataMeta().get("max_date"));
        return curveMapper.selectCurveDaily(maturity,
                from != null ? from : "2000-01-01",
                to != null ? to : maxDate);
    }

    public List<Map<String, Object>> shape(String from, String to) {
        return curveMapper.selectShape(from != null ? from : "2000-01-01",
                to != null ? to : LocalDate.now().format(D));
    }

    public List<Map<String, Object>> latestSnapshot() {
        return curveMapper.selectLatestSnapshot();
    }

    /** 跨期限 8×8 相关矩阵（FR-2.3）：近 window 个交易日 chg_bp 的 Pearson 相关。 */
    public Map<String, Object> correlation(int window) {
        // 交易日→自然日近似放大 1.6 倍取数，Java 侧按交易日数截断
        List<Map<String, Object>> rows = curveMapper.selectRecentForWindow((int) (window * 1.6) + 5);

        // pivot: date -> {maturity -> chg_bp}
        Map<String, Map<String, Double>> byDate = new LinkedHashMap<>();
        for (Map<String, Object> r : rows) {
            String date = String.valueOf(r.get("trade_date"));
            String mat = String.valueOf(r.get("maturity_code"));
            Object chg = r.get("chg_bp");
            if (chg == null) continue;
            byDate.computeIfAbsent(date, k -> new HashMap<>()).put(mat, ((Number) chg).doubleValue());
        }
        // 只保留最近 window 个交易日（且全期限齐全）
        List<String> dates = new ArrayList<>(byDate.keySet());
        Map<String, List<Double>> series = new LinkedHashMap<>();
        List<String> mats = new ArrayList<>();
        int taken = 0;
        for (int i = dates.size() - 1; i >= 0 && taken < window; i--) {
            Map<String, Double> m = byDate.get(dates.get(i));
            if (m.size() < 8) continue;
            if (mats.isEmpty()) mats.addAll(m.keySet().stream().sorted().toList());
            for (Map.Entry<String, Double> e : m.entrySet()) {
                series.computeIfAbsent(e.getKey(), k -> new ArrayList<>()).add(e.getValue());
            }
            taken++;
        }
        // 反转成时间正序
        series.values().forEach(java.util.Collections::reverse);

        double[][] corr = new double[mats.size()][mats.size()];
        for (int i = 0; i < mats.size(); i++) {
            for (int j = 0; j < mats.size(); j++) {
                corr[i][j] = i == j ? 1.0 : pearson(series.get(mats.get(i)), series.get(mats.get(j)));
            }
        }
        Map<String, Object> out = new HashMap<>();
        out.put("window", taken);
        out.put("maturities", mats);
        out.put("matrix", corr);
        return out;
    }

    /** 近 window 个交易日变动排行（FR-2.3）：累计变动 bp + 平均绝对变动 bp。 */
    public List<Map<String, Object>> ranking(int window) {
        List<Map<String, Object>> rows = curveMapper.selectRecentForWindow((int) (window * 1.6) + 5);
        Map<String, List<Double>> series = new LinkedHashMap<>();
        Map<String, List<String>> datesByMat = new LinkedHashMap<>();
        for (Map<String, Object> r : rows) {
            String mat = String.valueOf(r.get("maturity_code"));
            Object chg = r.get("chg_bp");
            if (chg == null) continue;
            series.computeIfAbsent(mat, k -> new ArrayList<>()).add(((Number) chg).doubleValue());
            datesByMat.computeIfAbsent(mat, k -> new ArrayList<>()).add(String.valueOf(r.get("trade_date")));
        }
        List<Map<String, Object>> out = new ArrayList<>();
        for (Map.Entry<String, List<Double>> e : series.entrySet()) {
            List<Double> v = e.getValue();
            int from = Math.max(0, v.size() - window);
            List<Double> recent = v.subList(from, v.size());
            double cum = recent.stream().mapToDouble(Double::doubleValue).sum();
            double meanAbs = recent.stream().mapToDouble(Math::abs).average().orElse(0);
            Map<String, Object> m = new HashMap<>();
            m.put("maturity_code", e.getKey());
            m.put("cum_bp", Math.round(cum * 100) / 100.0);
            m.put("mean_abs_bp", Math.round(meanAbs * 100) / 100.0);
            m.put("days", recent.size());
            out.add(m);
        }
        out.sort((a, b) -> Double.compare((Double) b.get("mean_abs_bp"), (Double) a.get("mean_abs_bp")));
        return out;
    }

    private static double pearson(List<Double> x, List<Double> y) {
        int n = Math.min(x.size(), y.size());
        if (n < 3) return 0;
        double mx = 0, my = 0;
        for (int i = 0; i < n; i++) { mx += x.get(i); my += y.get(i); }
        mx /= n; my /= n;
        double sxy = 0, sxx = 0, syy = 0;
        for (int i = 0; i < n; i++) {
            double dx = x.get(i) - mx, dy = y.get(i) - my;
            sxy += dx * dy; sxx += dx * dx; syy += dy * dy;
        }
        return sxx == 0 || syy == 0 ? 0 : sxy / Math.sqrt(sxx * syy);
    }
}
