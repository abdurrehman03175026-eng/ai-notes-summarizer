"""Evaluate fine-tuned ./bart-base against reference summaries in samsum_dataset/test.csv."""

import argparse
from pathlib import Path
import evaluate
import pandas as pd

from src.summarizer import summarize_document

TEST_CSV = Path(__file__).resolve().parent.parent / "samsum_dataset" / "test.csv"


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate BART summarizer with ROUGE.")
    parser.add_argument("--samples", type=int, default=10, help="Number of test rows to evaluate.")
    args = parser.parse_args()

    df = pd.read_csv(TEST_CSV).dropna(subset=["dialogue", "summary"]).head(args.samples)
    rouge = evaluate.load("rouge")

    preds = []
    refs = df["summary"].astype(str).tolist()

    for dialogue in df["dialogue"].astype(str):
        res = summarize_document(dialogue, length_option="medium", style_option="paragraph")
        preds.append(res["raw_summary"])

    scores = rouge.compute(predictions=preds, references=refs, use_stemmer=True)
    print(f"=== ROUGE Evaluation on {len(df)} SAMSum Test Samples ===")
    for metric, value in scores.items():
        print(f"{metric}: {value:.4f}")


if __name__ == "__main__":
    main()
