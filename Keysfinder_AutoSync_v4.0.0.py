name: Keysfinder Deep AutoSync v4 (Every 3 Hours)

on:
  schedule:
    - cron: "0 */3 * * *"
  workflow_dispatch:

permissions:
  contents: write

jobs:
  deep-crawl-keysfinder:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout Repository
        uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.11"

      - name: Run Keysfinder v4 Deep Crawler
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
          GITHUB_REPOSITORY: ${{ github.repository }}
        run: |
          if [ -f "02_PLUGINS/A2G_Plugin_Keysfinder_v4.0.0.py" ]; then
            python3 02_PLUGINS/A2G_Plugin_Keysfinder_v4.0.0.py --sync
          elif [ -f "apps/a2g-keysfinder/A2G_Plugin_Keysfinder_v4.0.0.py" ]; then
            python3 apps/a2g-keysfinder/A2G_Plugin_Keysfinder_v4.0.0.py --sync
          else
            python3 A2G_Plugin_Keysfinder_v4.0.0.py --sync
          fi

      - name: Commit & Push Updated Vault
        run: |
          git config user.name "A2G AutoSync Bot"
          git config user.email "actions@users.noreply.github.com"
          git add apps/a2g-keysfinder/data/data.json
          git diff --staged --quiet || git commit -m "[Keysfinder v4] Scheduled Cloud Deep Crawl"
          git push
