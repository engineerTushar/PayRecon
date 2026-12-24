CREATE DATABASE IF NOT EXISTS payrecon;
USE payrecon;

CREATE TABLE IF NOT EXISTS reconciliation_runs (
    run_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    internal_count INT NOT NULL DEFAULT 0,
    gateway_count INT NOT NULL DEFAULT 0
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS internal_transactions (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    run_id BIGINT NOT NULL,
    internal_txn_id VARCHAR(64) NOT NULL,
    order_id VARCHAR(64) NOT NULL,
    amount DECIMAL(12,2) NOT NULL,
    status VARCHAR(20) NOT NULL,
    created_at DATETIME NULL,
    CONSTRAINT fk_internal_run FOREIGN KEY (run_id)
        REFERENCES reconciliation_runs(run_id),
    CONSTRAINT uq_internal_run_txn UNIQUE (run_id, internal_txn_id),
    INDEX idx_internal_order (run_id, order_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS gateway_transactions (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    run_id BIGINT NOT NULL,
    gateway_txn_id VARCHAR(64) NOT NULL,
    order_id VARCHAR(64) NOT NULL,
    amount DECIMAL(12,2) NOT NULL,
    status VARCHAR(20) NOT NULL,
    settled_at DATETIME NULL,
    CONSTRAINT fk_gateway_run FOREIGN KEY (run_id)
        REFERENCES reconciliation_runs(run_id),
    INDEX idx_gateway_order (run_id, order_id),
    INDEX idx_gateway_txn (run_id, gateway_txn_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS reconciliation_results (
    result_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    run_id BIGINT NOT NULL,
    order_id VARCHAR(64) NOT NULL,
    internal_txn_id VARCHAR(64) NULL,
    gateway_txn_id VARCHAR(64) NULL,
    issue_type VARCHAR(40) NOT NULL,
    internal_amount DECIMAL(12,2) NULL,
    gateway_amount DECIMAL(12,2) NULL,
    resolution_status VARCHAR(20) NOT NULL DEFAULT 'OPEN',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_result_run FOREIGN KEY (run_id)
        REFERENCES reconciliation_runs(run_id),
    INDEX idx_result_run_status (run_id, resolution_status),
    INDEX idx_result_order (run_id, order_id)
) ENGINE=InnoDB;
