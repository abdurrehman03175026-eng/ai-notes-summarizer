# AI Notes Summarizer

A full-stack **AI Notes Summarizer** web application built with **FastAPI**, **SQLite**, and a fine-tuned **`facebook/bart-base`** sequence-to-sequence model. Students can upload lecture notes (PDF, DOCX, TXT) or paste text, inspect cleaned source previews, generate structured summaries (short, medium, long; headings, bullets, paragraph), extract key terms and key points, save summaries to a private user dashboard, and export to PDF, DOCX, or TXT.

---

## Project Structure

```text
17166_ai_lab/
├── app.py                      # FastAPI server (Auth, Extraction, Summarization, Dashboard, Export)
├── src/
│   ├── database.py             # SQLite schema (users, sessions, documents)
│   ├── auth.py                 # PBKDF2-HMAC-SHA256 password hashing & session management
│   ├── preprocessing.py        # PDF, DOCX, TXT extraction & whitespace/page-break cleaning
│   ├── summarizer.py           # Fine-tuned ./bart-base inference, chunking & key extraction
│   └── exporter.py             # TXT, DOCX, and PDF export generators
├── static/
│   ├── index.html              # Workspace & Private Dashboard UI
│   ├── styles.css              # Responsive styling
│   └── app.js                  # Frontend state, API calls, loading/error states
├── scripts/
│   ├── dataset_analysis.py     # Pandas dataset analysis for knkarthick/samsum
│   └── evaluate_model.py       # ROUGE-1 / ROUGE-2 / ROUGE-L evaluation on test subset
├── tests/
│   └── test_app.py             # Pytest suite (Auth, Isolation, Preprocessing, Summarization, Export)
├── bart-base/                  # Fine-tuned facebook/bart-base weights & tokenizer
├── samsum_dataset/             # Local SAMSum dataset (train.csv, validation.csv, test.csv)
├── train.ipynb                 # Model fine-tuning notebook
├── requirements.txt            # Python dependencies
└── .gitignore                  # Git ignore rules
```

---

## Part 1 – Summarization Dataset & Sources

- **Dataset:** [`knkarthick/samsum`](https://huggingface.co/datasets/knkarthick/samsum) (SAMSum Corpus)
- **License:** CC BY-NC-ND 4.0 (research & educational use)
- **Fields:** `id`, `dialogue` (source text), `summary` (reference summary)
- **Sample Counts:**
  - `train.csv`: 14,731 samples
  - `validation.csv`: 818 samples
  - `test.csv`: 819 samples
- **Subset Selection:** For local ROUGE benchmarking (`scripts/evaluate_model.py`), we select the first 10–20 non-null rows from `samsum_dataset/test.csv` to keep CPU evaluation fast and reproducible.
- Run dataset analysis:
  ```bash
  python scripts/dataset_analysis.py
  ```

---

## Setup & Running the App

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
2. **Start the web server:**
   ```bash
   python app.py
   ```
3. Open **http://127.0.0.1:8000** in your browser.

---

## Part 6 – Summary Quality, Testing & Limitations

### Running Automated Tests
```bash
python -m pytest -v
```

### Running ROUGE Evaluation
```bash
python scripts/evaluate_model.py --samples 10
```

### Human Evaluation Checklist
| Criterion | Check |
| :--- | :--- |
| **Factual Consistency** | Summary statements are grounded in the source text without fabricated claims. |
| **Coverage** | Main topics, decisions, and key concepts from the document are included. |
| **Readability** | Headings, bullet points, and sentences flow clearly for study review. |
| **Conciseness** | Redundant phrasing and filler are removed while preserving meaning. |

### Known Limitations
- **Domain Shift:** `bart-base` was fine-tuned on conversational/dialogue notes (`samsum`); highly technical equations or dense academic prose may produce shorter, more general summaries.
- **Scanned PDFs:** `pypdf` extracts embedded text only; image-only scanned PDFs without OCR cannot be extracted.
- **Chunking:** Very long documents (>450 tokens) are summarized per chunk and then combined, which may lose minor cross-section details.

---

## Part 7 – GitHub Submission

After pushing to GitHub, invite `malaikarajpoot523@gmail.com` as a collaborator under **Settings → Collaborators** in your GitHub repository.
