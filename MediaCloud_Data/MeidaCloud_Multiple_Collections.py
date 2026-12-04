
import os
import time
import logging
from pathlib import Path
from datetime import date

import pandas as pd
import mediacloud.api
from dotenv import load_dotenv


# =====================================================
# 1. GENERAL SETTINGS
# =====================================================

BASE_DIR = Path(__file__).resolve().parent

OUTPUT_DIR = BASE_DIR / "MediaCloud_Data"

START_DATE = date(2021, 1, 1)
END_DATE = date.today()

SAMPLE_LIMIT = 1000
SOURCES_LIMIT = 1000

COLLECTION_IDS = [
    34412234,
    38379429,
    262985212,
    186572516,
    262985208,
    262985236
]

# Media Cloud query for all stories
QUERY = "*"


# =====================================================
# 2. LOGGING
# =====================================================

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.FileHandler(
            OUTPUT_DIR / "MediaCloud_Extraction.log",
            encoding="utf-8"
        ),
        logging.StreamHandler()
    ]
)

logger = logging.getLogger(__name__)


# =====================================================
# 3. API AUTHENTICATION
# =====================================================

load_dotenv(BASE_DIR / ".env")

API_KEY = os.getenv("MEDIACLOUD_API_KEY")

if not API_KEY:
    raise ValueError(
        "Media Cloud API Key not found. "
        "Check your .env file."
    )

mc_search = mediacloud.api.SearchApi(API_KEY)
mc_directory = mediacloud.api.DirectoryApi(API_KEY)


# =====================================================
# 4. HELPER FUNCTIONS
# =====================================================

def save_csv(data, file_path):

    df = pd.DataFrame(data)

    df.to_csv(
        file_path,
        index=False,
        encoding="utf-8-sig"
    )

    logger.info(
        f"Saved: {file_path.name} | Rows: {len(df)}"
    )

    return len(df)


def get_collection_metadata(collection_id):

    try:
        return mc_directory.collection(collection_id)

    except Exception as e:
        logger.warning(
            f"Could not retrieve collection metadata "
            f"for {collection_id}: {e}"
        )
        return {}


# =====================================================
# 5. EXTRACT COUNT OVER TIME
# =====================================================

def extract_count_over_time(collection_id, folder):

    logger.info(
        f"Extracting time series for {collection_id}"
    )

    data = mc_search.story_count_over_time(
        query=QUERY,
        start_date=START_DATE,
        end_date=END_DATE,
        collection_ids=[collection_id]
    )

    records = []

    for item in data:

        records.append({
            "date": str(item.get("date", "")),
            "count": item.get("count", 0)
        })

    save_csv(
        records,
        folder / "Count_Over_Time.csv"
    )

    return len(records)


# =====================================================
# 6. EXTRACT SOURCES
# =====================================================

def extract_sources(collection_id, folder):

    logger.info(
        f"Extracting sources for {collection_id}"
    )

    all_sources = []
    offset = 0
    page_size = 100

    while True:

        response = mc_directory.source_list(
            collection_id=collection_id,
            limit=page_size,
            offset=offset
        )

        page = response.get("results", [])

        if not page:
            break

        all_sources.extend(page)

        logger.info(
            f"Collection {collection_id}: "
            f"{len(all_sources)} sources retrieved"
        )

        if response.get("next") is None:
            break

        offset += len(page)

    save_csv(
        all_sources,
        folder / "Sources.csv"
    )

    return len(all_sources)


# =====================================================
# 7. EXTRACT SAMPLE STORIES
# =====================================================

def extract_sample_stories(collection_id, folder):

    logger.info(
        f"Extracting sample stories for {collection_id}"
    )

    stories = mc_search.story_sample(
        query=QUERY,
        start_date=START_DATE,
        end_date=END_DATE,
        collection_ids=[collection_id],
        limit=SAMPLE_LIMIT,
        expanded=False
    )

    records = []

    for story in stories:

        records.append({
            "story_id": story.get("id"),
            "publish_date": str(
                story.get("publish_date", "")
            ),
            "indexed_date": str(
                story.get("indexed_date", "")
            ),
            "title": story.get("title"),
            "media_name": story.get("media_name"),
            "media_url": story.get("media_url"),
            "url": story.get("url"),
            "language": story.get("language")
        })

    save_csv(
        records,
        folder / "Sample_Stories.csv"
    )

    return len(records)


# =====================================================
# 8. EXTRACT COLLECTION SUMMARY
# =====================================================

def extract_summary(
    collection_id,
    folder,
    metadata,
    time_series_rows,
    source_rows,
    sample_rows,
    total_stories,
    status
):

    summary = [{
        "collection_id": collection_id,
        "collection_name": metadata.get("name"),
        "platform": metadata.get("platform"),
        "start_date": str(START_DATE),
        "end_date": str(END_DATE),
        "total_stories": total_stories,
        "time_series_rows": time_series_rows,
        "source_count": source_rows,
        "sample_story_count": sample_rows,
        "sample_limit": SAMPLE_LIMIT,
        "extraction_status": status
    }]

    save_csv(
        summary,
        folder / "Collection_Summary.csv"
    )


# =====================================================
# 9. MAIN EXTRACTION PROCESS
# =====================================================

def process_collection(collection_id):

    logger.info("=" * 60)

    logger.info(
        f"STARTING COLLECTION: {collection_id}"
    )

    folder = OUTPUT_DIR / f"Collection_{collection_id}"

    folder.mkdir(
        parents=True,
        exist_ok=True
    )

    metadata = get_collection_metadata(collection_id)

    total_stories = None
    time_rows = 0
    source_rows = 0
    sample_rows = 0

    errors = []

    # Total story count
    try:

        result = mc_search.story_count(
            query=QUERY,
            start_date=START_DATE,
            end_date=END_DATE,
            collection_ids=[collection_id]
        )

        if isinstance(result, dict):
            total_stories = result.get(
                "total",
                result.get("count")
            )
        else:
            total_stories = result

        logger.info(
            f"Total stories: {total_stories}"
        )

    except Exception as e:

        errors.append(f"Story count: {e}")

        logger.exception(
            f"Story count failed: {collection_id}"
        )

    # Time series
    try:

        time_rows = extract_count_over_time(
            collection_id,
            folder
        )

    except Exception as e:

        errors.append(f"Time series: {e}")

        logger.exception(
            f"Time series failed: {collection_id}"
        )

    # Sources
    try:

        source_rows = extract_sources(
            collection_id,
            folder
        )

    except Exception as e:

        errors.append(f"Sources: {e}")

        logger.exception(
            f"Sources extraction failed: {collection_id}"
        )

    # Sample stories
    try:

        sample_rows = extract_sample_stories(
            collection_id,
            folder
        )

    except Exception as e:

        errors.append(f"Sample stories: {e}")

        logger.exception(
            f"Sample extraction failed: {collection_id}"
        )

    # Status
    status = (
        "SUCCESS" if not errors
        else "PARTIAL_SUCCESS"
    )

    if len(errors) == 4:
        status = "FAILED"

    extract_summary(
        collection_id=collection_id,
        folder=folder,
        metadata=metadata,
        time_series_rows=time_rows,
        source_rows=source_rows,
        sample_rows=sample_rows,
        total_stories=total_stories,
        status=status
    )

    if errors:

        with open(
            folder / "Extraction_Errors.txt",
            "w",
            encoding="utf-8"
        ) as file:

            file.write("\n".join(errors))

    logger.info(
        f"FINISHED COLLECTION: {collection_id} "
        f"| STATUS: {status}"
    )

    return {
        "collection_id": collection_id,
        "status": status,
        "total_stories": total_stories,
        "time_series_rows": time_rows,
        "source_count": source_rows,
        "sample_count": sample_rows
    }


# =====================================================
# 10. RUN ALL COLLECTIONS
# =====================================================

def main():

    results = []

    for index, collection_id in enumerate(
        COLLECTION_IDS
    ):

        try:

            result = process_collection(collection_id)

            results.append(result)

        except Exception as e:

            logger.exception(
                f"Unexpected error for {collection_id}"
            )

            results.append({
                "collection_id": collection_id,
                "status": "FAILED",
                "error": str(e)
            })

        # Avoid making requests too quickly
        if index < len(COLLECTION_IDS) - 1:
            time.sleep(2)

    # Final report
    save_csv(
        results,
        OUTPUT_DIR / "All_Collections_Report.csv"
    )

    logger.info("=" * 60)
    logger.info("ALL COLLECTIONS PROCESSED")
    logger.info("=" * 60)


if __name__ == "__main__":
    main()
