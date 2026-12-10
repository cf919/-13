-- 统一平台 MySQL 8 结构（由 SQLite 实际结构生成，2026-11-29）
-- 用法：mysql -u tea_user -p tea_platform < schema_mysql.sql

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

CREATE TABLE IF NOT EXISTS `agent_logs` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,
  `created_at` VARCHAR(255) NULL,
  `question` VARCHAR(255) NULL,
  `intent` VARCHAR(255) NULL,
  `tools` VARCHAR(255) NULL,
  `answer` LONGTEXT NULL,
  `steps_json` LONGTEXT NULL,
  `elapsed_ms` DOUBLE NULL
, PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `daily` (
  `date` VARCHAR(255) NULL,
  `platform` VARCHAR(255) NULL,
  `n` INT NULL,
  `skus` INT NULL,
  `unit_median` DOUBLE NULL,
  `net_median` DOUBLE NULL,
  `net_p10` DOUBLE NULL,
  `net_p90` DOUBLE NULL,
  `neg_pct` DOUBLE NULL
, PRIMARY KEY (`date`,`platform`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `feasible` (
  `profile` VARCHAR(255) NULL,
  `variety` VARCHAR(255) NULL,
  `variety_cn` VARCHAR(255) NULL,
  `grade` VARCHAR(255) NULL,
  `platform` VARCHAR(255) NULL,
  `province` VARCHAR(255) NULL,
  `state` VARCHAR(255) NULL,
  `n_quotes` INT NULL,
  `net_neutral_500g` DOUBLE NULL,
  `logistics_delta` DOUBLE NULL,
  `net_score` DOUBLE NULL,
  `region_score` DOUBLE NULL,
  `region_confidence` VARCHAR(255) NULL,
  `payback_score` DOUBLE NULL,
  `pay_days` INT NULL,
  `barrier_score` DOUBLE NULL,
  `stability_score` DOUBLE NULL,
  `total_score` DOUBLE NULL,
  `income_500jin` DOUBLE NULL,
  `need_prep` VARCHAR(512) NULL
, PRIMARY KEY (`profile`,`variety`,`grade`,`platform`,`province`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `items` (
  `sku_key` VARCHAR(255) NULL,
  `title` VARCHAR(512) NULL,
  `variety` VARCHAR(255) NULL,
  `variety_cn` VARCHAR(255) NULL,
  `grade` VARCHAR(255) NULL,
  `craft` VARCHAR(255) NULL,
  `pack` VARCHAR(255) NULL,
  `spec_g` DOUBLE NULL,
  `platform_n` INT NULL,
  `platforms` VARCHAR(512) NULL,
  `price_min` DOUBLE NULL,
  `price_max` DOUBLE NULL,
  `price_med` DOUBLE NULL,
  `spread` DOUBLE NULL,
  `net_opt` DOUBLE NULL,
  `net_neutral` DOUBLE NULL,
  `net_cons` DOUBLE NULL,
  `best_platform` VARCHAR(255) NULL,
  `net_best` DOUBLE NULL,
  `net_worst` DOUBLE NULL,
  `days` INT NULL,
  `n_quotes` INT NULL,
  `price_first` DOUBLE NULL,
  `price_last` DOUBLE NULL,
  `price_change_pct` DOUBLE NULL,
  `url` VARCHAR(512) NULL,
  `negative` INT NULL
, PRIMARY KEY (`sku_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX `idx_items_variety` ON `items` (`variety`);
CREATE INDEX `idx_items_grade` ON `items` (`grade`);

CREATE TABLE IF NOT EXISTS `kb_chunks` (
  `chunk_id` VARCHAR(255) NULL,
  `doc_id` VARCHAR(255) NULL,
  `doc_title` VARCHAR(255) NULL,
  `section` VARCHAR(512) NULL,
  `content` LONGTEXT NULL,
  `source_path` VARCHAR(512) NULL
, PRIMARY KEY (`chunk_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX `idx_kb_chunks_doc_id` ON `kb_chunks` (`doc_id`);

CREATE TABLE IF NOT EXISTS `kb_docs` (
  `doc_id` VARCHAR(255) NULL,
  `title` VARCHAR(512) NULL,
  `source_path` VARCHAR(512) NULL,
  `chunk_n` INT NULL
, PRIMARY KEY (`doc_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `meta` (
  `k` VARCHAR(255) NULL,
  `v` VARCHAR(255) NULL
, PRIMARY KEY (`k`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `monthly` (
  `month` VARCHAR(255) NULL,
  `price` DOUBLE NULL,
  `index_value` DOUBLE NULL,
  `volume_ton` DOUBLE NULL,
  `suspect_unit` INT NULL
, PRIMARY KEY (`month`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `news_monthly` (
  `month` VARCHAR(255) NULL,
  `region` VARCHAR(255) NULL,
  `news_n` DOUBLE NULL,
  `news_neg_n` DOUBLE NULL,
  `news_sent_mean` DOUBLE NULL,
  `news_production_n` DOUBLE NULL,
  `news_weather_disaster_n` DOUBLE NULL,
  `news_policy_n` DOUBLE NULL,
  `news_trade_price_n` DOUBLE NULL,
  `news_culture_tourism_n` DOUBLE NULL
, PRIMARY KEY (`month`,`region`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `outliers` (
  `sku_key` VARCHAR(255) NULL,
  `platform` VARCHAR(255) NULL,
  `variety` VARCHAR(255) NULL,
  `grade` VARCHAR(255) NULL,
  `pack` VARCHAR(255) NULL,
  `spec_g` DOUBLE NULL,
  `unit_price_500g` DOUBLE NULL,
  `net_neutral` DOUBLE NULL,
  `snapshot_date` VARCHAR(255) NULL,
  `anomaly_class` VARCHAR(255) NULL,
  `rule` VARCHAR(255) NULL,
  `note` VARCHAR(512) NULL,
  `robust_keep` INT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX `idx_outliers_sku_key` ON `outliers` (`sku_key`);
CREATE INDEX `idx_outliers_platform` ON `outliers` (`platform`);
CREATE INDEX `idx_outliers_snapshot_date` ON `outliers` (`snapshot_date`);
CREATE INDEX `idx_outliers_anomaly_class` ON `outliers` (`anomaly_class`);
CREATE INDEX `idx_outliers_variety` ON `outliers` (`variety`);
CREATE INDEX `idx_outliers_grade` ON `outliers` (`grade`);
CREATE INDEX `idx_outliers_rule` ON `outliers` (`rule`);

CREATE TABLE IF NOT EXISTS `pairs` (
  `pair_id` VARCHAR(255) NULL,
  `sku_key` VARCHAR(255) NULL,
  `variety` VARCHAR(255) NULL,
  `spec_g` DOUBLE NULL,
  `platform_hi` VARCHAR(255) NULL,
  `platform_lo` VARCHAR(255) NULL,
  `price_hi` DOUBLE NULL,
  `price_lo` DOUBLE NULL,
  `spread` DOUBLE NULL,
  `in_7day_set` INT NULL,
  `spec_equal` INT NULL,
  `price_positive` INT NULL,
  `in_1113_table` INT NULL,
  `price_table_matches` INT NULL,
  `pass` INT NULL
, PRIMARY KEY (`pair_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX `idx_pairs_sku_key` ON `pairs` (`sku_key`);
CREATE INDEX `idx_pairs_variety` ON `pairs` (`variety`);

CREATE TABLE IF NOT EXISTS `poi` (
  `record_key` VARCHAR(255) NULL,
  `poi_id` VARCHAR(255) NULL,
  `name` VARCHAR(255) NULL,
  `region_id` VARCHAR(255) NULL,
  `region_name` VARCHAR(255) NULL,
  `longitude` DOUBLE NULL,
  `latitude` DOUBLE NULL,
  `poi_type` VARCHAR(255) NULL,
  `tags` LONGTEXT NULL,
  `tea_relevance` VARCHAR(255) NULL,
  `provider` VARCHAR(255) NULL,
  `license` VARCHAR(255) NULL,
  `source_url` VARCHAR(512) NULL
, PRIMARY KEY (`record_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX `idx_poi_region_id` ON `poi` (`region_id`);

CREATE TABLE IF NOT EXISTS `prefs` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,
  `created_at` VARCHAR(255) NULL,
  `region` VARCHAR(255) NULL,
  `variety` VARCHAR(255) NULL,
  `budget` DOUBLE NULL,
  `crafts` VARCHAR(255) NULL
, PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX `idx_prefs_variety` ON `prefs` (`variety`);

CREATE TABLE IF NOT EXISTS `weather_daily` (
  `date` VARCHAR(32) NULL,
  `region` VARCHAR(64) NULL,
  `region_name` VARCHAR(128) NULL,
  `latitude` DOUBLE NULL,
  `longitude` DOUBLE NULL,
  `timezone` VARCHAR(64) NULL,
  `weather_code` INT NULL,
  `temperature_max_c` DOUBLE NULL,
  `temperature_min_c` DOUBLE NULL,
  `precipitation_mm` DOUBLE NULL,
  `rain_mm` DOUBLE NULL,
  `precipitation_hours` DOUBLE NULL,
  `wind_speed_max_kmh` DOUBLE NULL,
  `wind_gusts_max_kmh` DOUBLE NULL,
  `shortwave_radiation_mj_m2` DOUBLE NULL,
  `et0_mm` DOUBLE NULL,
  `source` VARCHAR(128) NULL,
  `data_type` VARCHAR(255) NULL,
  `collected_at_utc` VARCHAR(64) NULL,
  `source_url` TEXT NULL
, PRIMARY KEY (`date`, `region`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tea_region` (
  `id` VARCHAR(64) NULL,
  `name` VARCHAR(128) NULL,
  `city` VARCHAR(64) NULL,
  `county` VARCHAR(64) NULL,
  `level` VARCHAR(32) NULL,
  `latitude` DOUBLE NULL,
  `longitude` DOUBLE NULL,
  `tea_types` VARCHAR(255) NULL,
  `intro` TEXT NULL,
  `cover_img` VARCHAR(255) NULL,
  `source_url` TEXT NULL
, PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `region_media` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,
  `region_id` VARCHAR(64) NULL,
  `path` VARCHAR(255) NULL,
  `caption` VARCHAR(255) NULL,
  `credit` VARCHAR(255) NULL,
  `license` VARCHAR(255) NULL,
  `sort` INT NULL,
  `source_url` VARCHAR(512) NULL
, PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX `idx_region_media_region` ON `region_media` (`region_id`);

CREATE TABLE IF NOT EXISTS `quotes` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,
  `sku_key` VARCHAR(255) NULL,
  `platform` VARCHAR(255) NULL,
  `snapshot_date` VARCHAR(255) NULL,
  `title` VARCHAR(512) NULL,
  `variety` VARCHAR(255) NULL,
  `variety_raw` VARCHAR(255) NULL,
  `grade` VARCHAR(255) NULL,
  `craft` VARCHAR(255) NULL,
  `pack` VARCHAR(255) NULL,
  `pack_row` VARCHAR(255) NULL,
  `spec_g` DOUBLE NULL,
  `list_price` DOUBLE NULL,
  `unit_price_500g` DOUBLE NULL,
  `url` VARCHAR(512) NULL,
  `trace_id` VARCHAR(512) NULL,
  `freshness_flag` VARCHAR(255) NULL,
  `net_opt` DOUBLE NULL,
  `net_neutral` DOUBLE NULL,
  `net_cons` DOUBLE NULL,
  `commission_cny` DOUBLE NULL,
  `pack_cost_500g` DOUBLE NULL,
  `logistics_cny` DOUBLE NULL,
  `capital_cny` DOUBLE NULL,
  `cost_breakdown` LONGTEXT NULL,
  `pay_days_used` DOUBLE NULL,
  `commission_rate_used` DOUBLE NULL,
  `return_rate_used` DOUBLE NULL,
  `logistics_used` DOUBLE NULL,
  `net_negative` INT NULL,
  `scenario_note` VARCHAR(512) NULL,
  `u` DOUBLE NULL,
  `net` DOUBLE NULL,
  `spec` DOUBLE NULL,
  `robust_keep` INT NULL,
  `anomaly_class` VARCHAR(255) NULL,
  `shop_rating_status` VARCHAR(255) NULL,
  `shop_dsr_mean_10` DOUBLE NULL,
  `shop_tier` VARCHAR(32) NULL,
  `sales_n` DOUBLE NULL,
  `sales_n_display` VARCHAR(64) NULL,
  `sales_n_basis` VARCHAR(255) NULL,
  `sales_n_source` VARCHAR(255) NULL,
  `sales_n_captured_at` VARCHAR(64) NULL,
  `reviews_n` DOUBLE NULL,
  `reviews_n_display` VARCHAR(64) NULL,
  `reviews_n_basis` VARCHAR(255) NULL,
  `reviews_n_source` VARCHAR(255) NULL,
  `reviews_n_captured_at` VARCHAR(64) NULL,
  `is_latest` INT NULL
, PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX `idx_quotes_sku_key` ON `quotes` (`sku_key`);
CREATE INDEX `idx_quotes_platform` ON `quotes` (`platform`);
CREATE INDEX `idx_quotes_snapshot_date` ON `quotes` (`snapshot_date`);
CREATE INDEX `idx_quotes_anomaly_class` ON `quotes` (`anomaly_class`);
CREATE INDEX `idx_quotes_variety` ON `quotes` (`variety`);
CREATE INDEX `idx_quotes_grade` ON `quotes` (`grade`);

CREATE TABLE IF NOT EXISTS `reco` (
  `profile` VARCHAR(255) NULL,
  `variety` VARCHAR(255) NULL,
  `variety_cn` VARCHAR(255) NULL,
  `grade` VARCHAR(255) NULL,
  `rank` INT NULL,
  `platform` VARCHAR(255) NULL,
  `province` VARCHAR(255) NULL,
  `state` VARCHAR(255) NULL,
  `total_score` DOUBLE NULL,
  `net_neutral_500g` DOUBLE NULL,
  `income_500jin` DOUBLE NULL,
  `region_pi` DOUBLE NULL,
  `region_confidence` VARCHAR(255) NULL,
  `pay_days` INT NULL,
  `n_quotes` INT NULL,
  `same_channel` INT NULL,
  `reason` VARCHAR(512) NULL,
  `need_prep` VARCHAR(512) NULL,
  `shop_quality_available` INT NULL,
  `shop_quality_note` VARCHAR(512) NULL
, PRIMARY KEY (`profile`,`variety`,`grade`,`rank`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX `idx_reco_platform` ON `reco` (`platform`);
CREATE INDEX `idx_reco_province` ON `reco` (`province`);

CREATE TABLE IF NOT EXISTS `reco_weights` (
  `scheme` VARCHAR(255) NULL,
  `w_cat` DOUBLE NULL,
  `w_price` DOUBLE NULL,
  `w_taste` DOUBLE NULL,
  `w_shop` DOUBLE NULL,
  `hard_filter` INT NULL,
  `legacy_def` INT NULL,
  `price_hit6` DOUBLE NULL,
  `rank1_hit` DOUBLE NULL,
  `purity6` DOUBLE NULL,
  `taste_hit6` DOUBLE NULL,
  `avg_gap` DOUBLE NULL,
  `coverage` DOUBLE NULL,
  `stability` DOUBLE NULL,
  `tie_profile_pct` DOUBLE NULL
, PRIMARY KEY (`scheme`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `region_prior` (
  `province` VARCHAR(255) NULL,
  `variety` VARCHAR(255) NULL,
  `variety_cn` VARCHAR(255) NULL,
  `prior` DOUBLE NULL,
  `prior_source` VARCHAR(512) NULL,
  `news_n` INT NULL,
  `news_share_pct` DOUBLE NULL,
  `pi_score` DOUBLE NULL,
  `confidence` VARCHAR(255) NULL,
  `usable_for_reco` INT NULL,
  `logistics_delta_cny` DOUBLE NULL
, PRIMARY KEY (`province`,`variety`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `regions` (
  `region_id` VARCHAR(255) NULL,
  `region_name` VARCHAR(255) NULL,
  `poi_count` INT NULL,
  `tea_poi_count` INT NULL,
  `longitude` DOUBLE NULL,
  `latitude` DOUBLE NULL
, PRIMARY KEY (`region_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `robust` (
  `scope` VARCHAR(255) NULL,
  `rule` VARCHAR(255) NULL,
  `n_valid` INT NULL,
  `n_kept` INT NULL,
  `n_excluded` INT NULL,
  `excluded_pct` DOUBLE NULL,
  `mean` DOUBLE NULL,
  `median` DOUBLE NULL
, PRIMARY KEY (`scope`,`rule`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `season` (
  `month` INT NULL,
  `seasonal_index` DOUBLE NULL,
  `mean_price` DOUBLE NULL,
  `n_years` INT NULL
, PRIMARY KEY (`month`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `shops` (
  `sku_key` VARCHAR(255) NULL,
  `title` VARCHAR(512) NULL,
  `unit_price_500g` DOUBLE NULL,
  `match_status` VARCHAR(255) NULL,
  `rating_status` VARCHAR(255) NULL,
  `dsr_mean_10` DOUBLE NULL,
  `dsr_n` INT NULL,
  `evidence` VARCHAR(255) NULL,
  `usable` INT NULL,
  `shop_tier` VARCHAR(255) NULL, PRIMARY KEY (`sku_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `wide_865` (
  `sample_id` VARCHAR(255) NULL,
  `sku_key` VARCHAR(255) NULL,
  `title` VARCHAR(512) NULL,
  `variety` VARCHAR(255) NULL,
  `grade` VARCHAR(255) NULL,
  `craft` VARCHAR(255) NULL,
  `pack` VARCHAR(255) NULL,
  `spec_g` VARCHAR(255) NULL,
  `pack_source` VARCHAR(255) NULL,
  `confidence` VARCHAR(255) NULL,
  `pack_cost_500g` VARCHAR(255) NULL,
  `spec_assumed` VARCHAR(255) NULL,
  `cbj_id` VARCHAR(255) NULL,
  `match_type` VARCHAR(255) NULL,
  `similarity` VARCHAR(255) NULL,
  `platform_n` VARCHAR(255) NULL,
  `price_min` VARCHAR(255) NULL,
  `price_max` VARCHAR(255) NULL,
  `anomaly_rules` VARCHAR(255) NULL,
  `anomaly_severity` VARCHAR(255) NULL,
  `anomaly_n` VARCHAR(255) NULL,
  `unit_price_500g_min` VARCHAR(255) NULL,
  `event_month` VARCHAR(255) NULL,
  `news_n` VARCHAR(255) NULL,
  `news_neg_n` VARCHAR(255) NULL,
  `news_sent_mean` VARCHAR(255) NULL,
  `event_source` VARCHAR(255) NULL,
  `ch_matched` VARCHAR(255) NULL,
  `ch_platform_n` VARCHAR(255) NULL,
  `ch_platforms` VARCHAR(255) NULL,
  `ch_price_min` VARCHAR(255) NULL,
  `ch_price_max` VARCHAR(255) NULL,
  `ch_price_med` VARCHAR(255) NULL,
  `ch_spread` VARCHAR(255) NULL,
  `ch_spec_g` VARCHAR(255) NULL,
  `ch_days` VARCHAR(255) NULL,
  `ch_latest_date` VARCHAR(255) NULL,
  `ch_latest_price_med` VARCHAR(255) NULL,
  `ch_anomaly_rules` VARCHAR(255) NULL,
  `ch_anomaly_sev` VARCHAR(255) NULL,
  `net_neutral_med` VARCHAR(255) NULL,
  `net_opt_med` VARCHAR(255) NULL,
  `net_cons_med` VARCHAR(255) NULL,
  `net_best_platform` VARCHAR(255) NULL,
  `net_best` VARCHAR(255) NULL,
  `net_worst` VARCHAR(255) NULL,
  `n_quotes` VARCHAR(255) NULL,
  `days` VARCHAR(255) NULL,
  `price_change_pct` VARCHAR(255) NULL,
  `keep_ratio_pct` VARCHAR(255) NULL,
  `data_status` VARCHAR(255) NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX `idx_wide_865_sku_key` ON `wide_865` (`sku_key`);
CREATE INDEX `idx_wide_865_variety` ON `wide_865` (`variety`);
CREATE INDEX `idx_wide_865_grade` ON `wide_865` (`grade`);

-- ---------- 兼容视图（与 SQLite 同名同义） ----------
CREATE OR REPLACE VIEW `channel_prices` AS
SELECT q.`sku_key`, q.`platform`, '公开聚合页' AS `channel_type`, q.`snapshot_date`, q.`title`,
       CASE q.`variety` WHEN 'tieguanyin' THEN '铁观音' WHEN 'rock_tea' THEN '岩茶' ELSE '其他茶' END AS `variety`,
       CASE q.`variety` WHEN 'tieguanyin' THEN 'tieguanyin' WHEN 'rock_tea' THEN 'rock_tea' ELSE 'other' END AS `variety_code`,
       q.`grade`, q.`craft`, q.`pack`, q.`spec_g`, q.`list_price`, q.`unit_price_500g`,
       q.`net_neutral`,
       NULL AS `original_price`, NULL AS `sales_30d`, NULL AS `rating`, NULL AS `rating_count`,
       NULL AS `region_province`, q.`commission_rate_used` AS `commission_rate`,
       q.`pay_days_used` AS `pay_days`, q.`logistics_used` AS `logistics_cost`,
       NULL AS `barrier`, q.`freshness_flag`, NULL AS `source_age_days`, q.`url`,
       q.`anomaly_class`, q.`shop_rating_status`, q.`shop_dsr_mean_10`, q.`is_latest`
FROM `quotes` q;

CREATE OR REPLACE VIEW `net_prices` AS
SELECT q.`sku_key`, q.`platform`, q.`snapshot_date`, q.`title`, q.`pack`, q.`spec_g`,
       q.`list_price`, q.`unit_price_500g`, q.`net_opt` AS `net_optimistic`,
       q.`net_neutral`, q.`net_cons` AS `net_conservative`, q.`pack_cost_500g` AS `pack_cost`,
       q.`cost_breakdown`, q.`commission_cny`, q.`logistics_cny`, q.`capital_cny`,
       q.`pay_days_used`, q.`commission_rate_used`,
       COALESCE(q.`scenario_note`, '') AS `assumption_note`, q.`is_latest`
FROM `quotes` q;

CREATE OR REPLACE VIEW `features` AS
SELECT i.`sku_key`, i.`title`, i.`variety`, i.`grade`, i.`craft`, i.`pack`, i.`spec_g`,
       i.`price_min`, i.`price_max`, i.`price_med`, i.`spread`, i.`net_neutral` AS `net_neutral_med`,
       COALESCE(w.`news_n`, 0) AS `news_n`, w.`news_neg_n`, w.`news_sent_mean`, i.`n_quotes`, i.`days`
FROM `items` i
LEFT JOIN (SELECT `sku_key`, AVG(`news_n`) AS `news_n`, AVG(`news_neg_n`) AS `news_neg_n`,
                  AVG(`news_sent_mean`) AS `news_sent_mean`
           FROM `wide_865` GROUP BY `sku_key`) w ON w.`sku_key` = i.`sku_key`;

CREATE OR REPLACE VIEW `anomalies` AS
SELECT o.`sku_key`, MAX(it.`title`) AS `title`, MAX(o.`variety`) AS `variety`,
       GROUP_CONCAT(DISTINCT o.`platform`) AS `platforms`,
       MIN(o.`unit_price_500g`) AS `price_min`, MAX(o.`unit_price_500g`) AS `price_max`,
       ROUND((MIN(o.`unit_price_500g`) + MAX(o.`unit_price_500g`)) / 2, 2) AS `price_med`,
       ROUND(MAX(o.`unit_price_500g`) / MIN(o.`unit_price_500g`), 2) AS `spread`,
       GROUP_CONCAT(DISTINCT o.`anomaly_class`) AS `rules`, o.`anomaly_class`,
       CASE o.`anomaly_class` WHEN '极端报价' THEN 3 WHEN '规格存疑' THEN 2 ELSE 1 END AS `severity`,
       GROUP_CONCAT(DISTINCT o.`note`) AS `evidence`, MAX(o.`rule`) AS `rules_detail`,
       MAX(it.`url`) AS `url`, MAX(o.`grade`) AS `grade`, MAX(o.`pack`) AS `pack`,
       MAX(o.`spec_g`) AS `spec_g`, COUNT(DISTINCT o.`platform`) AS `platform_n`,
       MAX(o.`robust_keep`) AS `robust_keep`
FROM `outliers` o LEFT JOIN `items` it ON it.`sku_key` = o.`sku_key`
WHERE o.`anomaly_class` <> '正常'
GROUP BY o.`sku_key`, o.`anomaly_class`;

CREATE OR REPLACE VIEW `monthly_index` AS
SELECT `month` AS `month_key`, `index_value`, `volume_ton`,
       `price` AS `avg_price_yuan_per_jin`, `suspect_unit`
FROM `monthly`;

SET FOREIGN_KEY_CHECKS = 1;
