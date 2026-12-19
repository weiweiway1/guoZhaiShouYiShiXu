package com.cnyyield.mapper;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;

import java.util.List;
import java.util.Map;

/** 曲线数据查询（yield_curve_daily / maturity_dict / curve_analysis_daily）。 */
@Mapper
public interface CurveMapper {

    @Select("SELECT maturity_code, maturity_months, label FROM maturity_dict ORDER BY maturity_months")
    List<Map<String, Object>> selectMaturities();

    @Select("""
            SELECT trade_date, ytm, chg_bp
            FROM yield_curve_daily
            WHERE curve_type = 'CGB' AND maturity_code = #{maturity}
              AND trade_date >= #{fromDate} AND trade_date <= #{toDate}
            ORDER BY trade_date
            """)
    List<Map<String, Object>> selectCurveDaily(@Param("maturity") String maturity,
                                               @Param("fromDate") String fromDate,
                                               @Param("toDate") String toDate);

    /** 多期限数据（联动分析/相关性用）：近 N 日全期限 chg_bp。 */
    @Select("""
            SELECT trade_date, maturity_code, ytm, chg_bp
            FROM yield_curve_daily
            WHERE curve_type = 'CGB' AND trade_date >= #{fromDate}
            ORDER BY trade_date
            """)
    List<Map<String, Object>> selectCurveAllMaturities(@Param("fromDate") String fromDate);

    @Select("""
            SELECT trade_date, level, slope, curvature,
                   spread_10y_1y, spread_30y_3m, state_label
            FROM curve_analysis_daily
            WHERE trade_date >= #{fromDate} AND trade_date <= #{toDate}
            ORDER BY trade_date
            """)
    List<Map<String, Object>> selectShape(@Param("fromDate") String fromDate,
                                          @Param("toDate") String toDate);

    /** 最新快照（仪表盘）：最新交易日的各期限 YTM 与单日变动。 */
    @Select("""
            SELECT d.maturity_code, d.ytm, d.chg_bp
            FROM yield_curve_daily d
            JOIN (SELECT MAX(trade_date) md FROM yield_curve_daily WHERE curve_type = 'CGB') t
              ON d.trade_date = t.md
            WHERE d.curve_type = 'CGB'
            ORDER BY (SELECT maturity_months FROM maturity_dict WHERE maturity_code = d.maturity_code)
            """)
    List<Map<String, Object>> selectLatestSnapshot();

    @Select("""
            SELECT MIN(trade_date) min_date, MAX(trade_date) max_date, COUNT(*) rows_total
            FROM yield_curve_daily WHERE curve_type = 'CGB'
            """)
    Map<String, Object> selectDataMeta();

    /** 最新数据日往前 window 个交易日（按日历近似，多取后 Java 截断）。 */
    @Select("""
            SELECT trade_date, maturity_code, ytm, chg_bp
            FROM yield_curve_daily
            WHERE curve_type = 'CGB'
              AND trade_date > DATE_SUB((SELECT MAX(trade_date) FROM yield_curve_daily), INTERVAL #{days} DAY)
            ORDER BY trade_date
            """)
    List<Map<String, Object>> selectRecentForWindow(@Param("days") int days);
}
