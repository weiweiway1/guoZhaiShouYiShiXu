package com.cnyyield.mapper;

import org.apache.ibatis.annotations.Insert;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/** 预测结果落库（FR-5.2 缓存落库）。 */
@Mapper
public interface PredictionMapper {

    @Insert("""
            INSERT INTO prediction_result
                (maturity_code, model_id, horizon, as_of_date, ytm_pred, interval_low, interval_high)
            VALUES (#{maturity}, #{model}, #{horizon}, #{asOf}, #{pred}, #{low}, #{high}) AS new
            ON DUPLICATE KEY UPDATE
                ytm_pred = new.ytm_pred, interval_low = new.interval_low, interval_high = new.interval_high,
                created_at = CURRENT_TIMESTAMP
            """)
    int upsertPrediction(@Param("maturity") String maturity, @Param("model") String model,
                         @Param("horizon") int horizon, @Param("asOf") String asOf,
                         @Param("pred") double pred, @Param("low") Double low, @Param("high") Double high);
}
