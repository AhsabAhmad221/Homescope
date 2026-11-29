from pathlib import Path

import pandas as pd

ABS_DIR = Path("data/raw/abs")
OUTPUT_PATH = Path("data/reference/postcode_lookup.csv")
GREATER_SYDNEY_CODE = "1GSYD"
SUBURBS_SHOWN = 3


def load_mesh_blocks():
    mesh = pd.read_excel(
        ABS_DIR / "MB_2021_AUST.xlsx",
        usecols=["MB_CODE_2021", "MB_CATEGORY_2021", "SA4_NAME_2021", "GCCSA_CODE_2021", "STATE_CODE_2021"],
        dtype=str,
        engine="openpyxl",
    )
    postcodes = pd.read_excel(ABS_DIR / "POA_2021_AUST.xlsx", usecols=["MB_CODE_2021", "POA_CODE_2021"], dtype=str, engine="openpyxl")
    suburbs = pd.read_excel(ABS_DIR / "SAL_2021_AUST.xlsx", usecols=["MB_CODE_2021", "SAL_NAME_2021"], dtype=str, engine="openpyxl")

    merged = mesh.merge(postcodes, on="MB_CODE_2021", how="inner").merge(suburbs, on="MB_CODE_2021", how="inner")
    merged = merged[(merged["STATE_CODE_2021"] == "1") & (merged["MB_CATEGORY_2021"] == "Residential")]
    merged["SAL_NAME_2021"] = merged["SAL_NAME_2021"].str.replace(r"\s*\((?:[^)]*- )?NSW\)$", "", regex=True)
    return merged


def make_suburb_label(suburb_counts):
    names = suburb_counts.index.tolist()
    label = ", ".join(names[:SUBURBS_SHOWN])
    if len(names) > SUBURBS_SHOWN:
        label += f" +{len(names) - SUBURBS_SHOWN} more"
    return label


def summarise_postcode(group):
    suburb_counts = group["SAL_NAME_2021"].value_counts()
    return pd.Series(
        {
            "suburbs": make_suburb_label(suburb_counts),
            "all_suburbs": "; ".join(sorted(suburb_counts.index)),
            "region": group["SA4_NAME_2021"].value_counts().index[0],
            "share_in_greater_sydney": (group["GCCSA_CODE_2021"] == GREATER_SYDNEY_CODE).mean(),
            "residential_mesh_blocks": len(group),
        }
    )


def build_lookup():
    mesh = load_mesh_blocks()
    lookup = mesh.groupby("POA_CODE_2021").apply(summarise_postcode, include_groups=False).reset_index()
    lookup = lookup.rename(columns={"POA_CODE_2021": "postcode"})
    lookup["postcode"] = lookup["postcode"].astype(int)
    lookup["in_greater_sydney"] = lookup["share_in_greater_sydney"] >= 0.5
    lookup["share_in_greater_sydney"] = lookup["share_in_greater_sydney"].round(3)
    return lookup


def main():
    lookup = build_lookup()
    if lookup["postcode"].duplicated().any():
        raise ValueError("Lookup has more than one row for a postcode")
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    lookup.to_csv(OUTPUT_PATH, index=False)

    sydney = lookup[lookup["in_greater_sydney"]]
    borderline = lookup[lookup["share_in_greater_sydney"].between(0.01, 0.99)]
    print(f"NSW postcodes: {len(lookup)}")
    print(f"Greater Sydney postcodes: {len(sydney)}")
    print(f"Postcodes split across the Greater Sydney boundary: {len(borderline)}")
    print(f"Saved {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
