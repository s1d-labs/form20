# form20

Form 20 ("Final Result Sheet", votes per polling station) of every state and UT of India, from the CEO and DEO websites.
Scope now: Lok Sabha 2024 and the latest assembly election of each state.

- `sources.py`: where each (state, election) is published and how to find its files (recon 2026-12-02).
- `collect.py` (task `collect`, project `form20-files`): one queue item per source; finds the file links, downloads each file
  once into the bucket (`files/<source>/...`), one record per file. Index pages are kept under `index/<source>/`.
- `f20parse.py`: parsers (text-layer ENCORE PDFs, UP Excel). Scans need OCR (next task).
- `net.py`: TLS fixes for government servers (missing intermediates, legacy renegotiation); certificate checks stay on.

These are public records. Not an official ECI product.
