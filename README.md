# Arena Detector

Arena Detector 是一个 Windows 桌面判定工具，可维护 Arena 历史采样库、根据问题与回复特征推测模型，并从事件文件或 Chrome DevTools Protocol 自动接收对战结果。

## 运行

需要 Python 3.10 或更高版本。建议先创建虚拟环境，避免与系统中其他 Python 工具的依赖相互影响：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python arena_app.py
```

应用默认在 `127.0.0.1:8765` 启动本地判定 API。如果端口被占用，会在后续 19 个端口中自动选择可用端口。实际地址可在应用设置页查看。

## 本地 API

```http
POST /api/judge
Content-Type: application/json

{
  "prompt": "问题文本",
  "response": "待判定回复",
  "settings": {
    "similarity_threshold": 0.6
  }
}
```

请求体上限为 1 MB。浏览器跨域调用只允许来自 `localhost`、`127.0.0.1` 或 `::1` 的页面；命令行和本地程序调用不受 Origin 限制。

## 监听后端

默认使用事件文件监听。可通过环境变量调整：

- `ARENA_EVENT_FILE`：Arena JSONL 事件文件路径。
- `ARENA_MODEL_MAP_PATH`：模型 ID 映射 JSON 文件路径。
- `ARENA_MONITOR_BACKEND=browser`：改用 Chrome CDP 监听。
- `ARENA_DETECTOR_API_PORT`：本地 API 首选端口。
- `ARENA_DETECTOR_DEBUG=1`：开启 pywebview 调试模式。

## 测试与打包

```powershell
python -m pytest -q
python build_exe.py
```

打包结果默认写入 `dist\arena_detector.exe`。可用 `ARENA_DETECTOR_DIST_DIR` 指定其他输出目录。

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).
