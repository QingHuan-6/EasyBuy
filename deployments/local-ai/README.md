# 本地检索和语音服务

Go 继续负责 Agent、权限、业务和 SSE。此目录只提供本地推理和开发用的向量库接口。启用方式见下表。所有服务只监听 127.0.0.1。

| 启动命令 | 端口 | 依赖及用途 |
| --- | --- | --- |
| python -B serve.py gpu | 18001 | PyTorch 2.11.0+cu128、torchvision 0.26.0+cu128、Transformers 5.4.0、Pillow、requests。共享一个 CUDA 进程，按请求串行推理 |
| python -B serve.py asr | 18004 | FunASR 1.3.1、PyTorch CPU，输入单声道 16 kHz PCM16，小端序，最长 60 秒 |
| python -B serve.py vectors | 19531 | pymilvus 3.0.5 和 milvus-lite 3.2.2，提供本项目使用的 Milvus REST 操作子集 |

## 配置

为三个进程设置相同的 SHOP_AI_HOME 和 SHOP_LOCAL_TOKEN。SHOP_AI_HOME 指向仓库外的可写目录。模型按以下相对路径存放，模型目录需包含原始权重、配置、分词器和图片预处理配置。启动时使用本地文件。

- models/BAAI/bge-m3
- models/BAAI/bge-reranker-v2-m3
- models/Qwen/Qwen3-VL-Embedding-2B
- models/iic/SenseVoiceSmall

开发模式下给 Go API 设置相同的 SHOP_LOCAL_TOKEN、SHOP_ASR_LOCAL=1、BOOTSTRAP_VECTOR_INDEX=true。此时采用内存配置，管理页的配置修改重启后恢复默认。使用 DeepSeek 官方服务时仅给 Go 进程设置 SHOP_USE_DEEPSEEK=true 和 DEEPSEEK_API_KEY，所有语言模型角色默认使用 deepseek-flash。去掉 SHOP_LOCAL_TOKEN 和 SHOP_ASR_LOCAL 即可恢复原项目的配置及语音路径。不要将本地令牌或云端密钥写入仓库。

上传功能连接 127.0.0.1:19000 上的本地 S3 服务，访问标识为 xzxglocal，密码是字符串 s3- 与本地令牌拼接后的 SHA-256 小写十六进制值。开发实例使用 rclone serve s3，存储在 SHOP_AI_HOME 下的 objects 目录。

## 验证与限制

- GET /health 返回服务名称及 ready。推理接口使用本地 Bearer 凭证。模型服务不需要云端密钥。
- GPU 服务提供 /v1/embeddings，以及原程序使用的 DashScope 格式图片、重排接口。管理后台中的 dashscope 表示序列化协议。文本为 1024 维，图片为 512 维，使用各自独立的集合。图片输入支持上传的图片数据和演示商品使用的 images.unsplash.com，首次读取演示图片需要联网。
- Android 端沿用 /api/v1/speech/realtime，录音结束后才返回 final，不提供实时逐字转写。
- 首次启动通过 Go 日志和管理员接口 /api/v1/admin/vector/status 检查三张集合的行数。原程序会跳过已有数据的集合，变更模型或替换存量商品时需重建相应索引。适配器的集合名和维度需与 Go 配置一致。
- 向量库文件位于 SHOP_AI_HOME 下的 shop.db。此配置面向单机开发，不能让多个写进程同时打开同一数据库。
