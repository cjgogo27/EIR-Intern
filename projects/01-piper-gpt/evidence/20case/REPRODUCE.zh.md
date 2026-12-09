# 复核与重绘

先看README.zh.md、CLAIM_EVIDENCE_MAP.zh.md和23页CASE_ATLAS.pdf。每组文件夹有中文解读、ACTIONS.tsv、程序（若job绑定）、原始证据。matched_command给出模型调用前后最近图像消息与完整匹配索引，不能拆成内部每个动作的独立时间点。

scripts保存本次只读取证、绘图与编辑脚本。脚本中的R/A/S/P路径是本机工作副本位置；更换机器先修改这些路径。source目录保存的全部原始帧约500MiB不重复装入交付包，选定关键帧及原始JSON已装入；需要完全重提取时依据DOWNLOAD_MANIFEST/ENRICH_MANIFEST和远程路径读取原存档。无需重跑任何仿真或训练。

SHA256清单覆盖交付文件，原始来源SHA另行保存；生成图是原始像素的排版，深度图仅着色显示。不得把红色理想结果填回实验数据库。
