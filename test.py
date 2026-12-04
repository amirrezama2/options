
import requests
import pandas as pd
from io import BytesIO
from pathlib import Path

# ==========================================
# 1. CONFIGURATION
# ==========================================

URL = (
    "https://cdn.cboe.com/api/global/us_indices/"
    "daily_prices/COR3M_History.csv"
)

START_DATE = "2021-01-01"
END_DATE = "2026-11-12"

BASE_DIR = Path(__file__).resolve().parent

RAW_DIR = BASE_DIR / "Raw"
PROCESSED_DIR = BASE_DIR / "Processed"
REPORT_DIR = BASE_DIR / "Reports"

for folder in [RAW_DIR, PROCESSED_DIR, REPORT_DIR]:
    folder.mkdir(parents=True, exist_ok=True)


# ==========================================
# 2. DOWNLOAD ORIGINAL CSV
# ==========================================

response = requests.get(URL, timeout=60)
response.raise_for_status()

if "text/csv" not in response.headers.get("Content-Type", ""):
    raise RuntimeError("Unexpected response format.")

# Preserve original downloaded file
raw_path = RAW_DIR / "COR3M_CBOE_Raw.csv"

raw_path.write_bytes(response.content)

print("Raw file downloaded successfully.")


# ==========================================
# 3. READ CSV
# ==========================================

df = pd.read_csv(BytesIO(response.content))

required_columns = [
    "DATE", "OPEN", "HIGH", "LOW", "CLOSE"
]

if not set(required_columns).issubset(df.columns):
    raise ValueError(
        f"Unexpected columns: {df.columns.tolist()}"
    )

# Parse dates: Cboe format is MM/DD/YYYY
df["DATE"] = pd.to_datetime(
    df["DATE"],
    format="%m/%d/%Y",
    errors="coerce"
)

price_columns = ["OPEN", "HIGH", "LOW", "CLOSE"]

for col in price_columns:
    df[col] = pd.to_numeric(
        df[col], errors="coerce"
    )

# Remove invalid dates
df = df.dropna(subset=["DATE"])

df = df.sort_values("DATE").reset_index(drop=True)


# ==========================================
# 4. INSPECT FULL HISTORICAL COVERAGE
# ==========================================

print("\nFULL DATASET")
print("First date:", df["DATE"].min())
print("Last date:", df["DATE"].max())
print("Total observations:", len(df))

print("\nObservations before July 2021:")

print(
    len(df[df["DATE"] < "2021-07-01"])
)

print("\nObservations from July 2021 onward:")

print(
    len(df[df["DATE"] >= "2021-07-01"])
)


# ==========================================
# 5. FILTER RESEARCH PERIOD
# ==========================================

research = df[
    (df["DATE"] >= START_DATE) &
    (df["DATE"] < END_DATE)
].copy()

# Flag observations before the public launch announcement
research["Pre_Launch_Flag"] = (
    research["DATE"] < "2021-07-01"
)

# Rename columns
research = research.rename(
    columns={
        "DATE": "Date",
        "OPEN": "Open",
        "HIGH": "High",
        "LOW": "Low",
        "CLOSE": "Close"
    }
)

# Save filtered observations
output_path = (
    PROCESSED_DIR / "COR3M_Daily_2021_2026.csv"
)

research.to_csv(output_path, index=False)


# ==========================================
# 6. FINAL SUMMARY
# ==========================================

print("\nRESEARCH DATASET")
print("Observations:", len(research))
print("First date:", research["Date"].min())
print("Last date:", research["Date"].max())

print("\nFirst 10 observations:")
print(research.head(10))

print("\nLast 10 observations:")
print(research.tail(10))

print("\nDataset saved:", output_path)
