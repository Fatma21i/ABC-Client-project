python seed_data.py
Remove-Item seed_data.py
git add -f deploy_data/*.parquet
git commit -m "data: seed dashboard parquet files"
git push

Remove-Item seed_data.py
git add -f deploy_data/*.parquet
git commit -m "data: add deploy_data parquet files"
git push
