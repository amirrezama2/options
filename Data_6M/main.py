import os
from  pathlib import Path
import pandas as pd

# Project Directories
BASE_DIR = Path(__file__).resolve().parent
INPUT_DIR = BASE_DIR / "BASE_DIR"
OUTPUT_DIR = BASE_DIR / "Filtered_Data"

#Create output directory if it doesn't exist
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

for file in INPUT_DIR.glob("*.csv"):
    df = pd.read_csv(file)
    df_spx = df[df["underlying"] == "SPX"].copy()
    df_spx = df_spx.to_csv("SPX_Only.csv", index=False)
# print(df_spx.head())
# print(f"number of observations: {len(df_spx)}")
