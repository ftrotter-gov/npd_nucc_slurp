# NUCC Slurp

NUCC Slurp combines the [NUCC taxonomy website](https://taxonomy.nucc.org/) with the
[official NUCC CSV](https://nucc.org/index.php/code-sets-mainmenu-41/provider-taxonomy-mainmenu-40/csv-mainmenu-57).
The website supplies explicit parent relationships and descriptions for grouping nodes.
The CSV supplies the published provider taxonomy codes. A separate crosswalk connects
those codes to Medicare specialties while preserving the NUCC hierarchy.

## Setup

Run these commands from the repository root.

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
```

## Refresh the Medicare specialty crosswalk

To refresh just the mapping, run the following command. It uses the existing
[merged NUCC data](data/merged_nucc_data.csv), so it can run from a fresh checkout
without downloading another NUCC CSV or scraping the taxonomy website.

```bash
python Step60_download_cms_crosswalk.py
```

The downloader reads the [CMS Medicare Provider and Supplier Taxonomy Crosswalk](https://data.cms.gov/data-api/v1/dataset/113eb0bc-0c9a-4d91-9f93-3f6b28c0bf6b/data).
It checks the number of records against the CMS row count, retrieves additional pages
as needed and validates the fields before replacing the previous files.

- [Source JSON](data/cms_taxonomy_crosswalk.json) preserves the CMS field names, values and row order.
- [Crosswalk CSV](data/cms_taxonomy_crosswalk.csv) contains one record per CMS row with NUCC match information.
- [Summary](data/cms_taxonomy_crosswalk_summary.txt) lists counts, missing codes and codes with deactivation dates.

### Using the crosswalk

Read both codes as strings to retain leading zeros such as `01`. Join `nucc_taxonomy_code`
to `combined_code` in `merged_nucc_data.csv`. The CSV trims whitespace and removes bracketed
footnote numbers from `medicare_specialty_code`. For example, `A0[7]` becomes `A0`, and
`medicare_specialty_code_raw` keeps the original value.

The mapping is many-to-many. Even the same pair of codes can have several provider
descriptions. For example, CMS lists both Hospital-General and Hospital-Acute Care under
`A0` and `282N00000X`. Keep the provider description when selecting individual rows.

- `nucc_match` describes the join result.
  - `matched` means the taxonomy code exists in the NUCC merge.
  - `no_taxonomy` means CMS supplied no taxonomy code for the row.
  - `unmatched` means CMS supplied a code absent from the NUCC merge.
- `nucc_code_id` is the NUCC website node ID when available. Use it to look up ancestors.
- `nucc_deactivation_date` comes from NUCC. A matched code can still have a deactivation date.

## Refresh both NUCC and CMS

Save the official NUCC 26.1 CSV as `~/Downloads/nucc_taxonomy_261.csv` and run
`bash go.sh`. It runs steps 10 through 40 followed by step 60. Step 50 is an optional
lineage check. For a different NUCC release, update the CSV path in `go.sh`.

| Script | What it produces |
| --- | --- |
| `Step10_scrape_nucc_ancestors.py` | All ancestor and child pairs, including self-links, in `data/nucc_parent_code.csv` and direct links in `data/immediate_parent_code.csv`. |
| `Step20_scrape_nucc_nodes.py` | Definitions, notes, dates and parent IDs in `data/nucc_codes.csv`. Raw node HTML is cached in `data/tables/`. |
| `Step30_parse_nucc_sources.py` | One row per source citation in `data/nucc_sources.csv` with node ID, source text, date, date note and extracted URLs. |
| `Step40_compare_nucc_data.py` | An outer join of the official and scraped records in `data/merged_nucc_data.csv`, comparison files in `data/subsets_from_merge/` and a report in `data/nucc_comparison_summary.txt`. |
| `Step50_Verification.py` | A console report checking five sample lineages against both the ancestor table and the immediate parent links. |
| `Step60_download_cms_crosswalk.py` | The CMS JSON, normalized CSV and summary described above. |

To compare an alternative CSV with the scraped data and update the crosswalk, run both steps.

```bash
python Step40_compare_nucc_data.py --download_csv /path/to/nucc_taxonomy.csv --scrapped_csv ./data/nucc_codes.csv
python Step60_download_cms_crosswalk.py
```

## Offline checks

```bash
python Step50_Verification.py
python -m unittest discover -s tests -v
```
