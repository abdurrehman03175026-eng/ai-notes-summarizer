"""Dataset analysis script for the SAMSum corpus (knkarthick/samsum)."""

from pathlib import Path
import pandas as pd

DATASET_DIR = Path(__file__).resolve().parent.parent / "samsum_dataset"


def analyze_split(name: str, csv_path: Path) -> dict:
    df = pd.read_csv(csv_path)
    df["dialogue_words"] = df["dialogue"].fillna("").astype(str).apply(lambda s: len(s.split()))
    df["summary_words"] = df["summary"].fillna("").astype(str).apply(lambda s: len(s.split()))
    return {
        "split": name,
        "rows": len(df),
        "missing_dialogue": int(df["dialogue"].isna().sum()),
        "missing_summary": int(df["summary"].isna().sum()),
        "avg_dialogue_words": round(float(df["dialogue_words"].mean()), 1),
        "max_dialogue_words": int(df["dialogue_words"].max()),
        "avg_summary_words": round(float(df["summary_words"].mean()), 1),
        "max_summary_words": int(df["summary_words"].max()),
    }


def main() -> None:
    print("=== SAMSum Dataset Analysis (knkarthick/samsum) ===")
    print("Source: https://huggingface.co/datasets/knkarthick/samsum")
    print("License: CC BY-NC-ND 4.0 (research & educational use)")
    print("Fields: id, dialogue (input), summary (reference)\n")

    rows = []
    for split in ["train", "validation", "test"]:
        path = DATASET_DIR / f"{split}.csv"
        if path.exists():
            rows.append(analyze_split(split, path))

    summary_df = pd.DataFrame(rows)
    print(summary_df.to_string(index=False))

    eval_subset_path = DATASET_DIR / "test.csv"
    if eval_subset_path.exists():
        test_df = pd.read_csv(eval_subset_path)
        subset = test_df.dropna(subset=["dialogue", "summary"]).head(20)
        print(
            f"\nManageable Evaluation Subset: First {len(subset)} clean rows from test.csv "
            "(selected for fast local CPU/GPU ROUGE benchmarking)."
        )


if __name__ == "__main__":
    main()
