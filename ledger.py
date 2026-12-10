"""Read the Mithya Retail Fund ledger from one consistent MySQL snapshot."""

import os
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import NamedTuple

import pymysql


class MissingLedger(ValueError):
    """The portal has no posted MRF journal lines in the required period."""


class LedgerUnavailable(RuntimeError):
    """The app could not connect to or read the portal."""


class LedgerRow(NamedTuple):
    date: date
    investor: str
    account: str
    sub_account: str
    account_name: str
    account_type: str
    amount: Decimal


@dataclass(frozen=True)
class LedgerSnapshot:
    rows: tuple[LedgerRow, ...]
    nav_total: Decimal


_POSTED_LINES = """
    FROM fund AS f
    JOIN journal_batch AS b ON b.fund_id = f.fund_id
    JOIN journal_transaction AS t ON t.batch_id = b.batch_id
    JOIN journal_line AS l ON l.transaction_id = t.transaction_id
"""
_FUND = " WHERE f.fund_code = 'MRF' AND b.status = 'POSTED'"


def load_ledger(nav_month: date) -> LedgerSnapshot:
    """Check the exact accounting period, then export all posted history to it."""
    period_code = f"{nav_month.year:04d}{nav_month.month:02d}"
    try:
        port = int(os.environ.get("PORT", "13306"))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError as exc:
        raise LedgerUnavailable("MySQL connection error. PORT must be a valid TCP port.") from exc

    try:
        with pymysql.connect(
            host="127.0.0.1", port=port, user="readonly", password="portal_dev_password",
            database="fund_accounting", charset="utf8mb4", connect_timeout=5,
            read_timeout=60, autocommit=True,
        ) as connection, connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            cursor.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
            cursor.execute(
                "SELECT 1" + _POSTED_LINES + _FUND + " AND b.period_code = %s LIMIT 1",
                (period_code,),
            )
            if cursor.fetchone() is None:
                raise MissingLedger(
                    f"General ledger transactions are not given for {nav_month:%B %Y}."
                )

            through_nav = _FUND + " AND b.period_code <= %s"
            cursor.execute(
                """SELECT t.transaction_date, i.investor_code, l.account_code,
                          l.sub_account_code, a.account_name, a.account_type, l.amount"""
                + _POSTED_LINES
                + """ JOIN investor AS i ON i.investor_id = l.investor_id
                      JOIN gl_account AS a ON a.account_code = l.account_code"""
                + through_nav
                + " ORDER BY t.transaction_date, i.investor_code, t.transaction_id, l.line_no",
                (period_code,),
            )
            rows = tuple(LedgerRow(*record) for record in cursor.fetchall())

            # Fund-level control independent of the investor mapping and workbook.
            cursor.execute(
                "SELECT COALESCE(SUM(l.amount), 0)" + _POSTED_LINES + through_nav
                + """ AND (l.account_code IN ('1010', '1100', '2010', '2100')
                        OR (l.account_code = '1200' AND l.sub_account_code IN
                            ('10', '20', '30', '40')))""",
                (period_code,),
            )
            nav_total, = cursor.fetchone()
        return LedgerSnapshot(rows, nav_total)
    except pymysql.MySQLError as exc:
        raise LedgerUnavailable(
            f"MySQL connection or query error. Check the local portal on port {port} "
            "and its readonly account."
        ) from exc
