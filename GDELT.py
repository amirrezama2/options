
import os
import time
from datetime import date, datetime, timezone

import pandas as pd
from google.cloud import bigquery


# ==========================================================
# 1. CONFIGURATION
# ==========================================================

PROJECT_ID = "YOUR_GOOGLE_CLOUD_PROJECT_ID"

START_DATE = date(2021, 1, 1)
END_DATE = datetime.now(timezone.utc).date()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(BASE_DIR, "GDELT")

# Maximum scanned bytes allowed per query (900 GB)
MAX_BYTES_BILLED = 900 * (1024 ** 3)

LOCATION = "US"

os.makedirs(OUTPUT_DIR, exist_ok=True)


# ==========================================================
# 2. CREATE OUTPUT FOLDERS
# ==========================================================

FOLDERS = {
    "volume": "01_News_Volume",
    "sentiment": "02_News_Sentiment",
    "topics": "03_News_Topics",
    "concentration": "04_News_Concentration",
    "events": "05_Event_Categories",
    "combined": "06_Combined"
}

for folder in FOLDERS.values():
    os.makedirs(os.path.join(OUTPUT_DIR, folder), exist_ok=True)


# ==========================================================
# 3. BIGQUERY CONNECTION
# ==========================================================

client = bigquery.Client(project=PROJECT_ID)

print("=" * 60)
print("GDELT DATA EXTRACTION")
print("=" * 60)

print(f"Start date: {START_DATE}")
print(f"End date:   {END_DATE}")
print(f"Output:     {OUTPUT_DIR}")


# ==========================================================
# 4. QUERY PARAMETERS
# ==========================================================

query_parameters = [
    bigquery.ScalarQueryParameter(
        "start_date", "DATE", START_DATE
    ),
    bigquery.ScalarQueryParameter(
        "end_date", "DATE", END_DATE
    )
]


# ==========================================================
# 5. QUERY EXECUTION FUNCTION
# ==========================================================

def run_query(sql, query_name):

    print(f"\nRunning: {query_name}")

    config = bigquery.QueryJobConfig(
        query_parameters=query_parameters,
        maximum_bytes_billed=MAX_BYTES_BILLED
    )

    # Estimate query cost before execution
    dry_config = bigquery.QueryJobConfig(
        query_parameters=query_parameters,
        dry_run=True,
        use_query_cache=False
    )

    dry_job = client.query(
        sql,
        job_config=dry_config,
        location=LOCATION
    )

    estimated_bytes = dry_job.total_bytes_processed or 0

    print(
        f"Estimated data processing: "
        f"{estimated_bytes / (1024 ** 3):.2f} GB"
    )

    if estimated_bytes > MAX_BYTES_BILLED:
        raise RuntimeError(
            f"{query_name} exceeds MAX_BYTES_BILLED. "
            "Increase the limit only after reviewing "
            "the estimated processing cost."
        )

    job = client.query(
        sql,
        job_config=config,
        location=LOCATION
    )

    df = job.result().to_dataframe(
        create_bqstorage_client=False
    )

    print(f"Downloaded observations: {len(df):,}")

    return df


# ==========================================================
# 6. GKG: DAILY NEWS VOLUME AND SENTIMENT
# ==========================================================

GKG_DAILY_SQL = """
SELECT

    PARSE_DATE(
        '%Y%m%d',
        CAST(DATE AS STRING)
    ) AS date,

    COUNT(DISTINCT DocumentIdentifier) AS news_volume,

    AVG(
        SAFE_CAST(
            SPLIT(Tone, ',')[SAFE_OFFSET(0)]
            AS FLOAT64
        )
    ) AS avg_tone,

    AVG(
        SAFE_CAST(
            SPLIT(Tone, ',')[SAFE_OFFSET(1)]
            AS FLOAT64
        )
    ) AS positive_score,

    AVG(
        SAFE_CAST(
            SPLIT(Tone, ',')[SAFE_OFFSET(2)]
            AS FLOAT64
        )
    ) AS negative_score,

    AVG(
        SAFE_CAST(
            SPLIT(Tone, ',')[SAFE_OFFSET(3)]
            AS FLOAT64
        )
    ) AS polarity

FROM
    `gdelt-bq.gdeltv2.gkg_partitioned`

WHERE

    _PARTITIONDATE BETWEEN @start_date AND @end_date

    AND DATE BETWEEN
        CAST(FORMAT_DATE('%Y%m%d', @start_date) AS INT64)
            * 1000000

        AND
        CAST(FORMAT_DATE('%Y%m%d', @end_date) AS INT64)
            * 1000000 + 235959

GROUP BY date

ORDER BY date
"""


# ==========================================================
# 7. GKG: NEWS TOPICS / THEMES
# ==========================================================

GKG_THEMES_SQL = """
WITH base AS (

    SELECT

        PARSE_DATE(
            '%Y%m%d',
            CAST(DATE AS STRING)
        ) AS date,

        DocumentIdentifier,

        V2Themes

    FROM
        `gdelt-bq.gdeltv2.gkg_partitioned`

    WHERE

        _PARTITIONDATE BETWEEN @start_date AND @end_date

        AND DATE BETWEEN
            CAST(FORMAT_DATE('%Y%m%d', @start_date) AS INT64)
                * 1000000

            AND
            CAST(FORMAT_DATE('%Y%m%d', @end_date) AS INT64)
                * 1000000 + 235959

        AND V2Themes IS NOT NULL
        AND V2Themes != ''

),

theme_rows AS (

    SELECT DISTINCT

        date,
        DocumentIdentifier,

        TRIM(
            SPLIT(theme_item, ',')[SAFE_OFFSET(0)]
        ) AS theme

    FROM base

    CROSS JOIN UNNEST(
        SPLIT(V2Themes, ';')
    ) AS theme_item

)

SELECT

    date,
    theme,

    COUNT(DISTINCT DocumentIdentifier) AS article_count

FROM theme_rows

WHERE theme IS NOT NULL
AND theme != ''

GROUP BY date, theme

ORDER BY date, article_count DESC
"""


# ==========================================================
# 8. EVENTS: EVENT CATEGORIES
# ==========================================================

EVENTS_SQL = """
SELECT

    PARSE_DATE(
        '%Y%m%d',
        CAST(SQLDATE AS STRING)
    ) AS date,

    EventRootCode,
    EventCode,

    COUNT(*) AS event_count,

    AVG(GoldsteinScale) AS avg_goldstein_scale,

    AVG(AvgTone) AS avg_event_tone,

    SUM(NumMentions) AS total_mentions,

    SUM(NumSources) AS total_sources,

    SUM(NumArticles) AS total_articles

FROM
    `gdelt-bq.gdeltv2.events_partitioned`

WHERE

    _PARTITIONDATE BETWEEN @start_date AND @end_date

    AND SQLDATE BETWEEN
        CAST(FORMAT_DATE('%Y%m%d', @start_date) AS INT64)

        AND
        CAST(FORMAT_DATE('%Y%m%d', @end_date) AS INT64)

GROUP BY
    date,
    EventRootCode,
    EventCode

ORDER BY
    date,
    event_count DESC
"""


# ==========================================================
# 9. EXPORT FUNCTION
# ==========================================================

def save_csv(df, folder_key, filename):

    folder = os.path.join(
        OUTPUT_DIR,
        FOLDERS[folder_key]
    )

    path = os.path.join(folder, filename)

    df.to_csv(
        path,
        index=False,
        encoding="utf-8-sig"
    )

    print(f"Saved: {path}")


# ==========================================================
# 10. EXTRACT DATA
# ==========================================================

try:

    # Daily volume and sentiment
    daily_df = run_query(
        GKG_DAILY_SQL,
        "Daily News Volume and Sentiment"
    )

    # News topics
    themes_df = run_query(
        GKG_THEMES_SQL,
        "Daily News Topics"
    )

    # Events
    events_df = run_query(
        EVENTS_SQL,
        "Daily Event Categories"
    )

    # Convert dates
    for df in [daily_df, themes_df, events_df]:

        if not df.empty:
            df["date"] = pd.to_datetime(df["date"])


    # ======================================================
    # 11. NEWS VOLUME
    # ======================================================

    volume_df = daily_df[
        ["date", "news_volume"]
    ].copy()

    save_csv(
        volume_df,
        "volume",
        "Daily_News_Volume.csv"
    )


    # ======================================================
    # 12. NEWS SENTIMENT
    # ======================================================

    sentiment_df = daily_df[
        [
            "date",
            "avg_tone",
            "positive_score",
            "negative_score",
            "polarity"
        ]
    ].copy()

    save_csv(
        sentiment_df,
        "sentiment",
        "Daily_News_Sentiment.csv"
    )


    # ======================================================
    # 13. NEWS TOPICS
    # ======================================================

    save_csv(
        themes_df,
        "topics",
        "Daily_News_Topics.csv"
    )


    # ======================================================
    # 14. NEWS CONCENTRATION (HHI)
    # ======================================================

    if not themes_df.empty:

        concentration_df = themes_df.copy()

        concentration_df["daily_total"] = (
            concentration_df.groupby("date")[
                "article_count"
            ].transform("sum")
        )

        concentration_df["theme_share"] = (
            concentration_df["article_count"]
            / concentration_df["daily_total"]
        )

        concentration_df["squared_share"] = (
            concentration_df["theme_share"] ** 2
        )

        hhi_df = (
            concentration_df
            .groupby("date", as_index=False)
            .agg(
                news_concentration_hhi=(
                    "squared_share", "sum"
                ),
                number_of_topics=(
                    "theme", "nunique"
                )
            )
        )

    else:

        hhi_df = pd.DataFrame(
            columns=[
                "date",
                "news_concentration_hhi",
                "number_of_topics"
            ]
        )

    save_csv(
        hhi_df,
        "concentration",
        "Daily_News_Concentration.csv"
    )


    # ======================================================
    # 15. EVENT CATEGORIES
    # ======================================================

    save_csv(
        events_df,
        "events",
        "Daily_Event_Categories.csv"
    )


    # ======================================================
    # 16. COMBINE DAILY DATA
    # ======================================================

    combined_df = daily_df.merge(
        hhi_df,
        on="date",
        how="left"
    )

    if not events_df.empty:

        events_daily = (
            events_df
            .groupby("date", as_index=False)
            .agg(
                total_events=("event_count", "sum"),
                avg_goldstein_scale=(
                    "avg_goldstein_scale", "mean"
                ),
                avg_event_tone=(
                    "avg_event_tone", "mean"
                ),
                total_event_mentions=(
                    "total_mentions", "sum"
                )
            )
        )

        combined_df = combined_df.merge(
            events_daily,
            on="date",
            how="left"
        )

    combined_df = combined_df.sort_values("date")

    save_csv(
        combined_df,
        "combined",
        "GDELT_Daily_Combined.csv"
    )


    # ======================================================
    # 17. COMPLETION REPORT
    # ======================================================

    print("\n" + "=" * 60)
    print("GDELT EXTRACTION COMPLETED")
    print("=" * 60)

    print(f"Start: {START_DATE}")
    print(f"End:   {END_DATE}")

    print(f"Daily observations: {len(daily_df):,}")
    print(f"Topic observations: {len(themes_df):,}")
    print(f"Event observations: {len(events_df):,}")

    print(f"\nOutput directory:\n{OUTPUT_DIR}")


except Exception as error:

    print("\nEXTRACTION FAILED")
    print(f"Error: {error}")

    raise
