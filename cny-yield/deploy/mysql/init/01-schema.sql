-- cny-yield 核心库表（概要设计第 4 节，v2.0 国债版）
-- MySQL 8 首次启动时由 docker-entrypoint-initdb.d 自动执行

CREATE DATABASE IF NOT EXISTS cny_yield DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE cny_yield;

-- 期限字典
CREATE TABLE IF NOT EXISTS maturity_dict (
    maturity_code  VARCHAR(4)   NOT NULL COMMENT '3M/6M/1Y/3Y/5Y/7Y/10Y/30Y',
    maturity_months SMALLINT    NOT NULL COMMENT '3,6,12,36,60,84,120,360（排序与 NS 拟合用）',
    label          VARCHAR(16)  NOT NULL COMMENT '3个月/.../30年',
    PRIMARY KEY (maturity_code)
) ENGINE=InnoDB COMMENT='期限字典';

-- 曲线主表（联合主键 curve+date+maturity）
CREATE TABLE IF NOT EXISTS yield_curve_daily (
    curve_type    VARCHAR(8)   NOT NULL COMMENT 'CGB=中债国债收益率曲线（预留扩展）',
    trade_date    DATE         NOT NULL,
    maturity_code VARCHAR(4)   NOT NULL,
    ytm           DECIMAL(8,4) NULL COMMENT '到期收益率（%，如 1.8427）',
    chg_bp        DECIMAL(8,2) NULL COMMENT '单日变动（基点，入库时预计算）',
    data_version  INT          NOT NULL DEFAULT 1,
    PRIMARY KEY (curve_type, trade_date, maturity_code),
    KEY idx_trade_date (trade_date),
    KEY idx_maturity (maturity_code)
) ENGINE=InnoDB COMMENT='国债收益率曲线日频数据';

-- 曲线分析预计算表（每日批量写入）
CREATE TABLE IF NOT EXISTS curve_analysis_daily (
    trade_date      DATE          NOT NULL,
    level           DECIMAL(8,4)  NULL COMMENT '水平因子（NS β0 或 PC1）',
    slope           DECIMAL(8,4)  NULL COMMENT '斜率（10Y−3M 或 NS β1）',
    curvature       DECIMAL(8,4)  NULL COMMENT '曲率（NS β2）',
    spread_10y_1y   DECIMAL(8,4)  NULL COMMENT '10Y−1Y 期限利差',
    spread_30y_3m   DECIMAL(8,4)  NULL COMMENT '30Y−3M 期限利差',
    state_label     VARCHAR(8)    NULL COMMENT '利率状态分段（UP/DOWN/FLAT）',
    PRIMARY KEY (trade_date)
) ENGINE=InnoDB COMMENT='曲线分析预计算';

-- 模型注册中心
CREATE TABLE IF NOT EXISTS model_registry (
    model_id        VARCHAR(32)  NOT NULL COMMENT '如 lstm_attn_v3',
    model_type      VARCHAR(16)  NOT NULL COMMENT 'RW/ARIMA/DIEBOLD_LI/LSTM/CNN_LSTM/LSTM_ATTN/TRANSFORMER',
    feature_version VARCHAR(16)  NOT NULL,
    window_l        INT          NOT NULL DEFAULT 60,
    horizons        VARCHAR(16)  NOT NULL DEFAULT '1,5,10',
    train_window    VARCHAR(32)  NULL,
    metrics_summary JSON         NULL COMMENT 'RMSE/MAE 摘要',
    artifact_path   VARCHAR(255) NULL,
    status          VARCHAR(8)   NOT NULL DEFAULT 'INACTIVE' COMMENT 'ACTIVE/INACTIVE',
    created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (model_id)
) ENGINE=InnoDB COMMENT='模型注册中心';

-- 实验记录（FR-4.5）
CREATE TABLE IF NOT EXISTS experiment_record (
    exp_id               BIGINT       NOT NULL AUTO_INCREMENT,
    model_id             VARCHAR(32)  NOT NULL,
    config_json          JSON         NULL,
    data_snapshot_version INT         NULL,
    feature_version      VARCHAR(16)  NULL,
    metrics_json         JSON         NULL COMMENT 'RMSE/MAE/MAPE/方向命中率/切片指标',
    dm_matrix_path       VARCHAR(255) NULL,
    git_commit           VARCHAR(64)  NULL,
    seed                 BIGINT       NULL,
    created_at           DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (exp_id)
) ENGINE=InnoDB COMMENT='实验记录';

-- 预测结果
CREATE TABLE IF NOT EXISTS prediction_result (
    id           BIGINT       NOT NULL AUTO_INCREMENT,
    maturity_code VARCHAR(4)  NOT NULL,
    model_id     VARCHAR(32)  NOT NULL,
    horizon      INT          NOT NULL COMMENT 'h∈{1,5,10}',
    as_of_date   DATE         NOT NULL,
    ytm_pred     DECIMAL(8,4) NOT NULL,
    interval_low  DECIMAL(8,4) NULL,
    interval_high DECIMAL(8,4) NULL,
    created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_pred (maturity_code, model_id, horizon, as_of_date)
) ENGINE=InnoDB COMMENT='预测结果';

-- 任务日志
CREATE TABLE IF NOT EXISTS task_log (
    id          BIGINT      NOT NULL AUTO_INCREMENT,
    task_type   VARCHAR(32) NOT NULL COMMENT 'DATA_UPDATE/BATCH_PREDICT/TRAIN/BACKFILL',
    status      VARCHAR(16) NOT NULL COMMENT 'RUNNING/SUCCESS/PARTIAL/FAILED',
    started_at  DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at DATETIME    NULL,
    error_msg   TEXT        NULL,
    trigger_by  VARCHAR(64) NOT NULL DEFAULT 'system',
    PRIMARY KEY (id),
    KEY idx_type_status (task_type, status)
) ENGINE=InnoDB COMMENT='调度任务日志';

-- 用户
CREATE TABLE IF NOT EXISTS user (
    id            BIGINT       NOT NULL AUTO_INCREMENT,
    username      VARCHAR(64)  NOT NULL,
    password_hash VARCHAR(128) NOT NULL,
    role          VARCHAR(16)  NOT NULL DEFAULT 'GUEST' COMMENT 'GUEST/RESEARCHER/ADMIN',
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_username (username)
) ENGINE=InnoDB COMMENT='用户';
