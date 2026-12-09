# 真机执行 · 一页纸速查

## 1. 连接信息

| 项 | 值 |
|---|---|
| 真机服务器 | `ssh ehr123@10.16.10.31`（密码 `<向负责人索取>`） |
| 项目目录 | `/home/ehr123/guava_piper_real/control_panel_collection_20261018` |
| Python | `/home/ehr123/guava_piper_real/.venv/bin/python` |
| 本地 ckpt | `/home/ehr123/models/checkpoint-99` |

## 2. 三个必须启动的服务

```bash
# ① SAM3 分割（端口 18219）—— 采集前必须手动起
cd /home/ehr123/codex/sam_ablation_20261016_v1/src
env CUDA_VISIBLE_DEVICES=0 SAM3_CKPT=/home/ehr123/sam3_models/sam3.pt \
  PYTHONPATH=.../sam_deps:.../src:.../src/third_party/sam3 \
  /home/ehr123/ENPIRE/.venv/bin/python -B -u \
  /home/ehr123/guava_piper_real/control_panel_collection_20261018/service/start_sam.py \
  --port 18219 --device cuda

# ② 本地模型服务（端口 18900）—— 用 ckpt 时启动
nohup /home/ehr123/ENPIRE/.venv/bin/python /home/ehr123/models/model_server.py \
  --model /home/ehr123/models/checkpoint-99 --port 18900 > /tmp/model.log 2>&1 &

# ③ 面板（端口 18733）
cd /home/ehr123/guava_piper_real/control_panel_collection_20261018
nohup /home/ehr123/guava_piper_real/.venv/bin/python server.py \
  --port 18733 --deployment deployment.json --runs runs > /tmp/panel.log 2>&1 &
```

远程看面板（在自己电脑上）：

```powershell
plink -N -L 18733:127.0.0.1:18733 ehr123@10.16.10.31
# 然后浏览器打开 http://127.0.0.1:18733
```

## 3. 用 API 还是用本地 ckpt

编辑 `deployment.json`：

```json
// 用云 API
"api_base_url": "https://www.juapi.net/v1",
"api_model": "gpt-6-astra"

// 用本地 ckpt（全离线）
"api_base_url": "http://127.0.0.1:18900/v1",
"api_model": "ckpt-99"
```

用本地时启动 worker 需要 `GUAVA_API_KEY=local`。

改完必须重算哈希：

```bash
python -c "import json,hashlib,pathlib;..."   # 见 HANDOFF 文档 4.5 节
```

## 4. 开跑前 8 项检查

```
□ 重新标定完成（6 个 ROI 的 z 偏差跨度 < 5 mm）
□ 面板「相机对位检测」显示绿色
□ SAM3 在 18219 运行
□ 模型服务在 18900 运行（用本地时）
□ 机械臂使能、无报警、rest 位
□ 桌面平面已重拟合，z_floor 已更新
□ 道具摆放到位并拍照留档
□ 急停按钮在手边
```

## 5. 单次试次流程

```
1. 摆道具 → 拍照 → 记 run 编号
2. 面板选任务 → 确认指令 → 开始
3. 开始录像（顶视 + 外接 4K）
4. 观察并记录失败类别
5. 结束 → 停止 → 检查 runs/<id>/ 完整
6. 道具复位
```

## 6. 出问题先看这里

| 现象 | 先查 |
|---|---|
| 夹爪在空中闭合 | 标定是否失效（面板对位检测） |
| 测量 extents 特别大/特别小 | 相机遮挡、SAM3 是否在跑 |
| `move_short` 频繁 | `move_error_tolerance_m` 是否生效（应为 0.03） |
| 进程静默退出 | `dmesg` 是否有相机 USB 重枚举 |
| 模型回答很慢 | 看 `/tmp/model.log`，GPU 是否被占 |

## 7. 绝对不能做

- ❌ 标定没做完就跑正式数据
- ❌ 中途移动顶视相机
- ❌ 手动掰机械臂（会破坏标定）
- ❌ 在 worker 运行时另一个进程打开相机（会抢设备）
