$log = "C:\Users\user\local_indexer\indexing_final.log"
$progress = Select-String -LiteralPath $log -Pattern "Progress:" | Select-Object -Last 1
echo "=== Resuming from ==="
echo $progress
echo "=== Disk ==="
Get-PSDrive -PSProvider FileSystem 2>&1 | Select-Object Name, Root, @{N='FreeGB';E={[math]::Round($_.Free/1GB,2)}}
echo "=== Starting crawl ==="
python main.py >> indexing_final.log 2>&1
