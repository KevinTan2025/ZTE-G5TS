# 测试环境：真正的后端代码 + 模拟的路由器命令。用 tests/run.sh 构建和运行
FROM busybox:1.36.1-musl AS busybox

FROM debian:trixie-slim
RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends ca-certificates perl python3 nodejs npm procps fonts-noto-cjk >/dev/null \
 && mkdir /pw && cd /pw && npm init -y >/dev/null && npm install --silent --no-audit --no-fund playwright@1.56.0 \
 && npx playwright install --with-deps --only-shell chromium >/dev/null \
 && rm -rf /var/lib/apt/lists/* /root/.npm
# 发行版自带的 busybox 常常没有 tcpsvd，官方镜像里的有
COPY --from=busybox /bin/busybox /opt/busybox
ENV BUSYBOX=/opt/busybox NODE_PATH=/pw/node_modules PYTHONDONTWRITEBYTECODE=1
WORKDIR /repo
