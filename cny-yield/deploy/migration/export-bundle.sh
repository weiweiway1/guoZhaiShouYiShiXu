#!/usr/bin/env bash
# 迁移包制作脚本：在已部署机器上重打包（导出数据 + 工件 + 镜像）
# 用法：bash export-bundle.sh <迁移包目标目录>
#   例：bash export-bundle.sh /mnt/d/cny-yield-Win11迁移包
set -euo pipefail

BUNDLE="${1:?用法: export-bundle.sh <迁移包目录>}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"   # cny-yield 根
DEPLOY="$ROOT/deploy"
mkdir -p "$BUNDLE/backup" "$BUNDLE/images"

echo "[1/4] 确保基础设施运行 ..."
cd "$DEPLOY" && docker compose up -d
sleep 20

echo "[2/4] 导出 MySQL 全量数据（未压缩，cmd 重定向兼容）..."
docker exec cny-mysql mysqldump -uroot -pcny_root --databases cny_yield \
    --add-drop-database --routines --triggers --single-transaction \
    > "$BUNDLE/backup/cny_yield.sql"
grep -v "Using a password" /dev/null
echo "    $(du -h "$BUNDLE/backup/cny_yield.sql" | cut -f1)"

echo "[3/4] 打包工件卷（模型工件/Parquet/实验明细/图表）..."
docker run --rm -v cny-yield_artifact:/artifact -v "$BUNDLE/backup:/bk" \
    cny-yield-pipeline sh -c "tar czf /bk/artifact.tar.gz -C /artifact ."
echo "    $(du -h "$BUNDLE/backup/artifact.tar.gz" | cut -f1)"

echo "[4/4] 导出 5 个镜像（离线 load 用）..."
declare -A FILES=( ["mysql:8"]=mysql ["redis:7"]=redis ["cny-yield-pipeline"]=pipeline \
                   ["cny-yield-app-server"]=app-server ["cny-yield-nginx"]=nginx )
for img in "${!FILES[@]}"; do
    docker save "$img" -o "$BUNDLE/images/${FILES[$img]}.tar"
    echo "    $img -> images/${FILES[$img]}.tar ($(du -h "$BUNDLE/images/${FILES[$img]}.tar" | cut -f1))"
done

echo "完成。将源码目录与 一键部署.bat 一并放入 $BUNDLE 后即可整体拷贝。"
