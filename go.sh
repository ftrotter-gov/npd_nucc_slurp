#!/bin/bash
set -e
cd "$(dirname "$0")"

python Step10_scrape_nucc_ancestors.py
# If you need to redo step20 from-scratch.. you must delete the cache.
#rm ./data/tables/*
python Step20_scrape_nucc_nodes.py
python Step30_parse_nucc_sources.py
python Step40_compare_nucc_data.py --download_csv "$HOME/Downloads/nucc_taxonomy_261.csv" --scrapped_csv ./data/nucc_codes.csv
python Step60_download_cms_crosswalk.py
