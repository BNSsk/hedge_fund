-- Fund Accounting Portal: read-only copy of one fund's general ledger.
-- Mithya Capital is an imaginary company; all data is synthetic.

CREATE DATABASE IF NOT EXISTS fund_accounting CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE fund_accounting;

CREATE TABLE legal_entity (
    entity_id     INT          NOT NULL,
    entity_code   VARCHAR(12)  NOT NULL,
    entity_name   VARCHAR(100) NOT NULL,
    base_currency CHAR(3)      NOT NULL,
    PRIMARY KEY (entity_id),
    UNIQUE KEY uq_legal_entity_code (entity_code)
);

CREATE TABLE fund (
    fund_id        INT          NOT NULL,
    entity_id      INT          NOT NULL,
    fund_code      VARCHAR(12)  NOT NULL,
    fund_name      VARCHAR(100) NOT NULL,
    inception_date DATE         NOT NULL,
    status         VARCHAR(12)  NOT NULL,
    PRIMARY KEY (fund_id),
    UNIQUE KEY uq_fund_code (fund_code),
    KEY ix_fund_entity (entity_id),
    CONSTRAINT fk_fund_entity FOREIGN KEY (entity_id) REFERENCES legal_entity (entity_id)
);

CREATE TABLE investor (
    investor_id   INT          NOT NULL,
    fund_id       INT          NOT NULL,
    investor_code VARCHAR(8)   NOT NULL,
    investor_name VARCHAR(100) NOT NULL,
    currency      CHAR(3)      NOT NULL,
    launch_date   DATE         NOT NULL,
    close_date    DATE         NULL,
    status        VARCHAR(12)  NOT NULL,
    PRIMARY KEY (investor_id),
    UNIQUE KEY uq_investor_code (investor_code),
    KEY ix_investor_fund (fund_id),
    CONSTRAINT fk_investor_fund FOREIGN KEY (fund_id) REFERENCES fund (fund_id)
);

CREATE TABLE gl_account (
    account_code VARCHAR(8)  NOT NULL,
    account_name VARCHAR(60) NOT NULL,
    account_type VARCHAR(12) NOT NULL,
    PRIMARY KEY (account_code)
);

CREATE TABLE gl_sub_account (
    account_code     VARCHAR(8)  NOT NULL,
    sub_account_code VARCHAR(4)  NOT NULL,
    sub_account_name VARCHAR(60) NOT NULL,
    PRIMARY KEY (account_code, sub_account_code),
    CONSTRAINT fk_sub_account_account FOREIGN KEY (account_code) REFERENCES gl_account (account_code)
);

CREATE TABLE security (
    security_id   INT          NOT NULL,
    security_code VARCHAR(12)  NOT NULL,
    security_name VARCHAR(60)  NOT NULL,
    asset_class   VARCHAR(20)  NOT NULL,
    tranche_code  VARCHAR(12)  NULL,
    currency      CHAR(3)      NOT NULL,
    PRIMARY KEY (security_id),
    UNIQUE KEY uq_security_code (security_code)
);

CREATE TABLE transaction_type (
    type_code VARCHAR(6)  NOT NULL,
    type_name VARCHAR(40) NOT NULL,
    PRIMARY KEY (type_code)
);

CREATE TABLE journal_batch (
    batch_id    INT          NOT NULL,
    fund_id     INT          NOT NULL,
    period_code CHAR(6)      NOT NULL,
    batch_code  VARCHAR(16)  NOT NULL,
    batch_date  DATE         NOT NULL,
    batch_type  VARCHAR(12)  NOT NULL,
    description VARCHAR(200) NULL,
    status      VARCHAR(12)  NOT NULL,
    PRIMARY KEY (batch_id),
    UNIQUE KEY uq_batch_code (batch_code),
    KEY ix_batch_period (period_code),
    CONSTRAINT fk_batch_fund FOREIGN KEY (fund_id) REFERENCES fund (fund_id)
);

CREATE TABLE journal_transaction (
    transaction_id   INT          NOT NULL,
    batch_id         INT          NOT NULL,
    transaction_date DATE         NOT NULL,
    type_code        VARCHAR(6)   NOT NULL,
    reference        VARCHAR(40)  NULL,
    memo             VARCHAR(200) NULL,
    currency         CHAR(3)      NOT NULL,
    quantity         DECIMAL(18,6) NULL,
    price            DECIMAL(18,6) NULL,
    PRIMARY KEY (transaction_id),
    KEY ix_transaction_batch (batch_id),
    KEY ix_transaction_type (type_code),
    CONSTRAINT fk_transaction_batch FOREIGN KEY (batch_id) REFERENCES journal_batch (batch_id),
    CONSTRAINT fk_transaction_type FOREIGN KEY (type_code) REFERENCES transaction_type (type_code)
);

CREATE TABLE journal_line (
    line_id          INT           NOT NULL,
    transaction_id   INT           NOT NULL,
    line_no          INT           NOT NULL,
    investor_id      INT           NOT NULL,
    account_code     VARCHAR(8)    NOT NULL,
    sub_account_code VARCHAR(4)    NOT NULL,
    security_id      INT           NULL,
    amount           DECIMAL(20,2) NOT NULL,
    dr_cr            CHAR(2)       NOT NULL,
    comment          VARCHAR(200)  NULL,
    PRIMARY KEY (line_id),
    UNIQUE KEY uq_line (transaction_id, line_no),
    KEY ix_line_investor (investor_id),
    KEY ix_line_account (account_code, sub_account_code),
    KEY ix_line_security (security_id),
    CONSTRAINT fk_line_transaction FOREIGN KEY (transaction_id) REFERENCES journal_transaction (transaction_id),
    CONSTRAINT fk_line_investor FOREIGN KEY (investor_id) REFERENCES investor (investor_id),
    CONSTRAINT fk_line_account FOREIGN KEY (account_code, sub_account_code)
        REFERENCES gl_sub_account (account_code, sub_account_code),
    CONSTRAINT fk_line_security FOREIGN KEY (security_id) REFERENCES security (security_id)
);

-- Read-only access for anyone exploring or reporting from the portal copy.
-- (Defined here rather than via MYSQL_USER, whose entrypoint grant would be broader.)
CREATE USER IF NOT EXISTS 'readonly'@'%' IDENTIFIED BY 'portal_dev_password';
GRANT SELECT ON fund_accounting.* TO 'readonly'@'%';
