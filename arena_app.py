import os
import json
import difflib
import collections
import math
import time
import traceback
import webview
import threading

APP_DIR = os.path.dirname(os.path.abspath(__file__))
MONITOR_LOG_PATH = os.path.join(APP_DIR, "arena_monitor.log")
_MONITOR_LOG_LOCK = threading.Lock()
_TRAY_ICON = None
_TRAY_LOCK = threading.Lock()
_TRAY_MONITOR_ACTIVE = False


def create_tray_image(is_active=False):
    try:
        from PIL import Image, ImageDraw
    except Exception as e:
        monitor_log("Tray", f"创建托盘图标失败，Pillow 不可用: {e}")
        return None

    size = 64
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    fill = (21, 28, 38, 255)
    outline = (239, 68, 68, 255) if is_active else (47, 209, 199, 255)
    draw.ellipse((6, 6, size - 6, size - 6), fill=fill, outline=outline, width=4)
    draw.text((22, 17), "A", fill=(238, 242, 247, 255))
    dot = (44, 44, 56, 56)
    draw.ellipse(dot, fill=outline)
    return image


def update_tray_status(is_active):
    global _TRAY_MONITOR_ACTIVE
    _TRAY_MONITOR_ACTIVE = bool(is_active)
    with _TRAY_LOCK:
        icon = _TRAY_ICON
    if not icon:
        return
    try:
        icon.icon = create_tray_image(_TRAY_MONITOR_ACTIVE)
        icon.title = "Arena Detector - 监听中" if _TRAY_MONITOR_ACTIVE else "Arena Detector"
    except Exception as e:
        monitor_log("Tray", f"更新托盘状态失败: {e}")


def setup_system_tray(api):
    global _TRAY_ICON
    try:
        import pystray
        from pystray import Menu, MenuItem
    except Exception as e:
        monitor_log("Tray", f"托盘初始化失败，pystray 不可用: {e}")
        return

    with _TRAY_LOCK:
        if _TRAY_ICON:
            return

        image = create_tray_image(_TRAY_MONITOR_ACTIVE)
        if image is None:
            return

        def open_compact(icon, item):
            api.show_window("compact")

        def open_expanded(icon, item):
            api.show_window("expanded")

        def hide_window(icon, item):
            api.hide_to_tray()

        def quit_app(icon, item):
            api.close_app()

        menu = Menu(
            MenuItem("打开判定小窗", open_compact, default=True),
            MenuItem("打开管理面板", open_expanded),
            MenuItem("隐藏窗口", hide_window),
            Menu.SEPARATOR,
            MenuItem("退出程序", quit_app),
        )
        _TRAY_ICON = pystray.Icon("arena_detector", image, "Arena Detector", menu)

    try:
        _TRAY_ICON.run_detached()
        monitor_log("Tray", "系统托盘已启动")
    except Exception as e:
        monitor_log("Tray", f"系统托盘启动失败: {e}")


def stop_system_tray():
    global _TRAY_ICON
    with _TRAY_LOCK:
        icon = _TRAY_ICON
        _TRAY_ICON = None
    if icon:
        try:
            icon.stop()
        except Exception as e:
            monitor_log("Tray", f"系统托盘停止失败: {e}")


def monitor_log(tag, message):
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    thread_name = threading.current_thread().name
    line = f"[{ts}] [{thread_name}] [{tag}] {message}"
    print(line, flush=True)
    try:
        with _MONITOR_LOG_LOCK:
            with open(MONITOR_LOG_PATH, "a", encoding="utf-8") as f:
                f.write(line + "\n")
    except Exception:
        pass


def log_exception(tag, message):
    monitor_log(tag, message)
    monitor_log(tag, traceback.format_exc().rstrip())


def get_default_arena_event_path():
    override = os.environ.get("ARENA_EVENT_FILE") or os.environ.get("ARENA_EVENT_BRIDGE_PATH")
    if override:
        return os.path.abspath(os.path.expanduser(override))
    desktop_dir = os.path.dirname(APP_DIR)
    return os.path.join(desktop_dir, "useful", "projects", "普遍反代", "新测试版", "logs", "arena_events.jsonl")


def get_arena_monitor_backend():
    return str(os.environ.get("ARENA_MONITOR_BACKEND") or "event_file").strip().lower()


_MODEL_MAP_LOCK = threading.Lock()
_MODEL_ID_MAP = {}
_MODEL_MAP_PATH = None
_MODEL_MAP_MTIME = None


def get_default_arena_model_map_path():
    override = os.environ.get("ARENA_MODEL_MAP_PATH")
    if override:
        return os.path.abspath(os.path.expanduser(override))
    desktop_dir = os.path.dirname(APP_DIR)
    return os.path.join(
        desktop_dir,
        "useful",
        "projects",
        "竞技场",
        "lmarena 自用",
        "LMArenaBridge-main",
        "available_models.json",
    )


def load_arena_model_id_map():
    global _MODEL_ID_MAP, _MODEL_MAP_PATH, _MODEL_MAP_MTIME

    path = get_default_arena_model_map_path()
    if not os.path.exists(path):
        return {}

    try:
        mtime = os.path.getmtime(path)
    except Exception:
        return {}

    with _MODEL_MAP_LOCK:
        if _MODEL_MAP_PATH == path and _MODEL_MAP_MTIME == mtime:
            return dict(_MODEL_ID_MAP)

        try:
            with open(path, "r", encoding="utf-8") as f:
                raw_data = json.load(f)
        except Exception as e:
            monitor_log("ModelMap", f"读取 Arena 模型映射失败: path={path}, error={e}")
            return {}

        model_items = raw_data
        if isinstance(raw_data, dict):
            model_items = raw_data.get("models") or raw_data.get("data") or raw_data.get("items") or []

        id_map = {}
        if isinstance(model_items, list):
            for item in model_items:
                if not isinstance(item, dict):
                    continue
                model_id = str(item.get("id") or "").strip()
                model_name = str(item.get("displayName") or item.get("publicName") or item.get("name") or "").strip()
                if model_id and model_name:
                    id_map[model_id] = model_name

        _MODEL_ID_MAP = id_map
        _MODEL_MAP_PATH = path
        _MODEL_MAP_MTIME = mtime
        monitor_log("ModelMap", f"已加载 Arena 模型映射: count={len(id_map)}, path={path}")
        return dict(_MODEL_ID_MAP)


def resolve_arena_model_name(value):
    model_id = str(value or "").strip()
    if not model_id:
        return ""
    return load_arena_model_id_map().get(model_id, model_id)


def patch_drissionpage_in_memory():
    """在内存中对 DrissionPage 的 Listener, DataPacket 和 Response 进行 Monkey Patch，实现共享 CDP 会话和增量流数据抓取。"""
    try:
        from DrissionPage._units.listener import Listener, DataPacket, Response
        from DrissionPage._functions.settings import Settings as _S
        from DrissionPage._units.driver import Driver
        from DrissionPage.errors import WaitTimeoutError
        from base64 import b64decode
        import codecs
        from json import loads, JSONDecodeError
    except ImportError:
        print("[Patch] DrissionPage not installed, skip patching.")
        return

    # 1. 检查是否已经 patch 过了
    if hasattr(Response, 'stream'):
        print("[Patch] DrissionPage already patched in memory, skip.")
        return

    print("[Patch] Applying in-memory patches for DrissionPage...")

    # ===== 1. Listener __init__ 修改 =====
    _orig_listener_init = Listener.__init__
    def _patched_listener_init(self, owner):
        _orig_listener_init(self, owner)
        self._reuse_driver = False
        self._network_enabled = False
    Listener.__init__ = _patched_listener_init

    # ===== 2. DataPacket __init__ 流式支持 =====
    _orig_data_packet_init = DataPacket.__init__
    def _data_packet_init_stream(self, tab_id, target):
        _orig_data_packet_init(self, tab_id, target)
        self._stream = {'chunks': [], 'fullText': '', 'complete': False}
        self._stream_enabled = False
        self._stream_emitted = False
        self._stream_decoder = codecs.getincrementaldecoder('utf-8')('ignore')
    DataPacket.__init__ = _data_packet_init_stream

    # ===== 3. Stream helper functions =====
    def _listener_stream_dict(packet):
        stream = getattr(packet, '_stream', None)
        if not isinstance(stream, dict):
            stream = {'chunks': [], 'fullText': '', 'complete': False}
            packet._stream = stream
        stream.setdefault('chunks', [])
        stream.setdefault('fullText', '')
        stream.setdefault('complete', False)
        return stream

    def _listener_stream_text(packet, raw_data):
        if raw_data in (None, ''):
            return ''
        if isinstance(raw_data, (bytes, bytearray)):
            raw_bytes = bytes(raw_data)
        elif isinstance(raw_data, str):
            try:
                raw_bytes = b64decode(raw_data)
            except Exception:
                raw_bytes = raw_data.encode('utf-8', errors='ignore')
        else:
            raw_bytes = str(raw_data).encode('utf-8', errors='ignore')

        decoder = getattr(packet, '_stream_decoder', None)
        if decoder is None:
            decoder = codecs.getincrementaldecoder('utf-8')('ignore')
            packet._stream_decoder = decoder
        try:
            return decoder.decode(raw_bytes)
        except Exception:
            try:
                return raw_bytes.decode('utf-8', errors='ignore')
            except Exception:
                return ''

    def _listener_append_stream(packet, raw_data, source='dataReceived'):
        text = _listener_stream_text(packet, raw_data)
        if not text:
            return ''
        stream = _listener_stream_dict(packet)
        stream['chunks'].append({'data': text, 'source': source})
        stream['fullText'] = f"{stream.get('fullText', '')}{text}"
        packet._raw_body = stream['fullText']
        packet._base64_body = False
        return text

    def _listener_emit_stream_packet(listener, packet):
        if packet and not getattr(packet, '_stream_emitted', False):
            listener._caught.put(packet)
            packet._stream_emitted = True

    def _listener_attach_stream_response(listener, packet, request_id):
        driver = getattr(listener, '_driver', None)
        if not packet or getattr(packet, '_stream_enabled', False):
            return False
        if not driver or not getattr(driver, 'is_running', False):
            return False
        try:
            result = driver.run('Network.streamResourceContent', requestId=request_id)
        except Exception:
            return False

        packet._stream_enabled = True
        stream = _listener_stream_dict(packet)
        buffered = result.get('bufferedData') if isinstance(result, dict) else None
        if buffered not in (None, ''):
            _listener_append_stream(packet, buffered, 'bufferedData')
        stream['complete'] = False
        _listener_emit_stream_packet(listener, packet)
        return True

    def _listener_bind_extra_info(listener, request_id, packet):
        r = listener._extra_info_ids.get(request_id, None)
        if not r:
            return
        obj = r.get('obj', None)
        if obj is False:
            listener._extra_info_ids.pop(request_id, None)
            return
        if isinstance(obj, DataPacket):
            response = r.get('response', None)
            if response:
                obj._requestExtraInfo = r.get('request', None)
                obj._responseExtraInfo = response
                listener._extra_info_ids.pop(request_id, None)

    def _listener_finalize_stream(listener, request_id, failed_kwargs=None):
        packet = listener._request_ids.get(request_id, None)
        if not packet or not getattr(packet, '_stream_enabled', False):
            return False

        if failed_kwargs:
            packet._raw_fail_info = failed_kwargs
            packet._resource_type = failed_kwargs.get('type')
            packet.is_failed = True

        decoder = getattr(packet, '_stream_decoder', None)
        if decoder is not None:
            try:
                tail = decoder.decode(b'', final=True)
            except Exception:
                tail = ''
            if tail:
                stream = _listener_stream_dict(packet)
                stream['chunks'].append({'data': tail, 'source': 'decoder_tail'})
                stream['fullText'] = f"{stream.get('fullText', '')}{tail}"

        stream = _listener_stream_dict(packet)
        packet._raw_body = stream.get('fullText', '')
        packet._base64_body = False
        stream['complete'] = True
        _listener_bind_extra_info(listener, request_id, packet)
        listener._request_ids.pop(request_id, None)
        _listener_emit_stream_packet(listener, packet)
        listener._running_targets -= 1
        return True

    # ===== 4. Listener 方法重写 =====
    def _listener_debug_event(listener, event_name, kwargs, packet=None):
        attr = f"_arena_debug_{event_name}_count"
        count = getattr(listener, attr, 0) + 1
        setattr(listener, attr, count)
        if count > 20 and count % 100 != 0:
            return

        request_id = kwargs.get("requestId", "-")
        url = ""
        if isinstance(kwargs.get("request"), dict):
            url = kwargs["request"].get("url", "") or ""
        elif isinstance(kwargs.get("response"), dict):
            url = kwargs["response"].get("url", "") or ""
        resource_type = kwargs.get("type", "") or kwargs.get("resourceType", "") or ""
        packet_state = "packet=yes" if packet is not None else "packet=no"
        monitor_log("CDP", f"{event_name} #{count}: requestId={request_id} {packet_state} type={resource_type or '-'} url={url or '-'}")

    _orig_listener_start = Listener.start
    def _patched_listener_start(self, targets=None, is_regex=None, method=None, res_type=None):
        from time import sleep, perf_counter
        monitor_log(
            "Patch",
            f"Listener.start 调用: reuse={getattr(self, '_reuse_driver', False)} targets={targets!r} "
            f"is_regex={is_regex!r} method={method!r} res_type={res_type!r}"
        )
        if getattr(self, 'listening', False) and not (self._driver and getattr(self._driver, 'is_running', False)):
            self._driver = None
            self.listening = False
            if getattr(self, '_reuse_driver', False):
                self._network_enabled = False
        elif not getattr(self, 'listening', False) and not (self._driver and getattr(self._driver, 'is_running', False)):
            self._driver = None
            if getattr(self, '_reuse_driver', False):
                self._network_enabled = False

        if targets is not None:
            if is_regex is None:
                is_regex = False
        if targets or is_regex is not None or method or res_type:
            self.set_targets(targets, is_regex, method, res_type)
        self.clear()

        if self.listening:
            return

        if getattr(self, '_reuse_driver', False):
            self._driver = self._owner.driver
            if not getattr(self, '_network_enabled', False):
                self._driver.run('Network.enable')
                self._network_enabled = True
                monitor_log("Patch", "复用页面 driver 并执行 Network.enable")
        else:
            self._driver = Driver(self._target_id, self._address)
            self._driver.session_id = self._driver.run('Target.attachToTarget', targetId=self._target_id, flatten=True)['sessionId']
            self._driver.run('Network.enable')
            monitor_log("Patch", "创建独立 listener driver 并执行 Network.enable")

        self._set_callback()
        self.listening = True
        monitor_log("Patch", "Listener.start 完成，CDP 回调已绑定")
    Listener.start = _patched_listener_start

    _orig_listener_set_callback = Listener._set_callback
    def _patched_listener_set_callback(self):
        _orig_listener_set_callback(self)
        self._driver.set_callback('Network.dataReceived', self._data_received)
    Listener._set_callback = _patched_listener_set_callback

    def _patched_listener_pause(self, clear=True):
        if self.listening:
            driver = getattr(self, '_driver', None)
            if driver is not None:
                for event_name in (
                    'Network.requestWillBeSent',
                    'Network.requestWillBeSentExtraInfo',
                    'Network.responseReceived',
                    'Network.responseReceivedExtraInfo',
                    'Network.loadingFinished',
                    'Network.loadingFailed',
                    'Network.dataReceived',
                ):
                    try:
                        driver.set_callback(event_name, None)
                    except Exception:
                        pass
            self.listening = False
        if clear:
            self.clear()
    Listener.pause = _patched_listener_pause

    def _patched_listener_stop(self):
        if self.listening:
            try:
                _patched_listener_pause(self)
            except Exception:
                self.listening = False
                try:
                    self.clear()
                except Exception:
                    pass

        driver = getattr(self, '_driver', None)
        if getattr(self, '_reuse_driver', False):
            if getattr(self, '_network_enabled', False) and driver:
                try:
                    driver.run('Network.disable')
                except Exception:
                    pass
            self._network_enabled = False
            self._driver = None
        else:
            if driver:
                try:
                    driver.stop()
                except Exception:
                    pass
            self._driver = None
    Listener.stop = _patched_listener_stop

    _orig_listener_response_received = Listener._response_received
    def _patched_listener_response_received(self, **kwargs):
        _orig_listener_response_received(self, **kwargs)
        packet = self._request_ids.get(kwargs.get('requestId'), None)
        _listener_debug_event(self, "responseReceived", kwargs, packet)
        if packet is not None:
            attached = _listener_attach_stream_response(self, packet, kwargs.get('requestId'))
            if attached:
                _listener_debug_event(self, "streamResourceContent", kwargs, packet)
    Listener._response_received = _patched_listener_response_received

    def _patched_listener_data_received(self, **kwargs):
        packet = self._request_ids.get(kwargs.get('requestId'), None)
        if not packet or not getattr(packet, '_stream_enabled', False):
            return
        _listener_debug_event(self, "dataReceived", kwargs, packet)
        _listener_append_stream(packet, kwargs.get('data'), 'dataReceived')
    Listener._data_received = _patched_listener_data_received

    _orig_listener_loading_finished = Listener._loading_finished
    def _patched_listener_loading_finished(self, **kwargs):
        request_id = kwargs.get('requestId')
        packet = self._request_ids.get(request_id, None)
        if packet and getattr(packet, '_stream_enabled', False):
            self._running_requests -= 1
            if _listener_finalize_stream(self, request_id):
                _listener_debug_event(self, "loadingFinished", kwargs, packet)
                return
        _orig_listener_loading_finished(self, **kwargs)
    Listener._loading_finished = _patched_listener_loading_finished

    _orig_listener_loading_failed = Listener._loading_failed
    def _patched_listener_loading_failed(self, **kwargs):
        request_id = kwargs.get('requestId')
        packet = self._request_ids.get(request_id, None)
        if packet and getattr(packet, '_stream_enabled', False):
            self._running_requests -= 1
            if _listener_finalize_stream(self, request_id, failed_kwargs=kwargs):
                _listener_debug_event(self, "loadingFailed", kwargs, packet)
                return
        _orig_listener_loading_failed(self, **kwargs)
    Listener._loading_failed = _patched_listener_loading_failed

    # ===== 5. Response / DataPacket stream 属性添加 =====
    def _response_stream_property(self):
        return getattr(self._data_packet, '_stream', None)
    Response.stream = property(_response_stream_property)
    Response._stream = property(_response_stream_property)

    print("[Patch] In-memory patches applied successfully!")


def get_ngrams(text, n=2):
    return [text[i:i+n] for i in range(len(text)-n+1)]

def cosine_similarity(text1, text2, n=2):
    t1 = str(text1 or "").lower()
    t2 = str(text2 or "").lower()
    ngrams1 = get_ngrams(t1, n)
    ngrams2 = get_ngrams(t2, n)
    if not ngrams1 or not ngrams2:
        return 0.0
    vec1 = collections.Counter(ngrams1)
    vec2 = collections.Counter(ngrams2)
    intersection = set(vec1.keys()) & set(vec2.keys())
    numerator = sum(vec1[x] * vec2[x] for x in intersection)
    sum1 = sum(val**2 for val in vec1.values())
    sum2 = sum(val**2 for val in vec2.values())
    denominator = math.sqrt(sum1) * math.sqrt(sum2)
    if not denominator:
        return 0.0
    return numerator / denominator

def sequence_similarity(text1, text2):
    return difflib.SequenceMatcher(None, str(text1 or ""), str(text2 or "")).ratio()

_CP1252_TO_LATIN1 = str.maketrans({
    '\u20ac': '\x80', '\u201a': '\x82', '\u0192': '\x83', '\u201e': '\x84', '\u2026': '\x85',
    '\u2020': '\x86', '\u2021': '\x87', '\u02c6': '\x88', '\u2030': '\x89', '\u0160': '\x8a',
    '\u2039': '\x8b', '\u0152': '\x8c', '\u017d': '\x8e', '\u2018': '\x91', '\u2019': '\x92',
    '\u201c': '\x93', '\u201d': '\x94', '\u2022': '\x95', '\u2013': '\x96', '\u2014': '\x97',
    '\u02dc': '\x98', '\u2122': '\x99', '\u0161': '\x9a', '\u203a': '\x9b', '\u0153': '\x9c',
    '\u017e': '\x9e', '\u0178': '\x9f',
})

def parse_lmarena_stream(raw_body):
    try:
        mapped = raw_body.translate(_CP1252_TO_LATIN1)
        raw_body = mapped.encode("latin-1").decode("utf-8")
    except Exception:
        pass

    content_a = []
    content_b = []

    for line in raw_body.split('\n'):
        line = line.strip()
        if not line:
            continue
        colon_idx = line.find(':')
        if colon_idx < 1:
            continue
        prefix = line[:colon_idx]
        payload = line[colon_idx+1:]

        if prefix == 'a0':
            try:
                val = json.loads(payload)
                if isinstance(val, str):
                    content_a.append(val)
            except Exception:
                pass
        elif prefix == 'b0':
            try:
                val = json.loads(payload)
                if isinstance(val, str):
                    content_b.append(val)
            except Exception:
                pass

    return "".join(content_a), "".join(content_b)

def extract_prompt_from_payload(post_data):
    try:
        data = json.loads(post_data)
        if "messages" in data and isinstance(data["messages"], list) and len(data["messages"]) > 0:
            last_msg = data["messages"][-1]
            if isinstance(last_msg, dict) and "content" in last_msg:
                return last_msg["content"]
        if "prompt" in data:
            return data["prompt"]
    except Exception:
        pass
    return ""

class ModelRevealPollThread:
    """轮询判定身份翻牌的线程"""
    def __init__(self, api, monitor, prompt, resp_a, resp_b):
        self.api = api
        self.monitor = monitor
        self.prompt = prompt
        self.resp_a = resp_a
        self.resp_b = resp_b
        self.running = True
        
    def start(self):
        threading.Thread(target=self._run, daemon=True).start()
        
    def stop(self):
        self.running = False
        
    def _run(self):
        lock_js = """
        (() => {
            window._arena_anchors = { a: null, b: null };
            const elements = document.querySelectorAll('*');
            for (let el of elements) {
                if (el.children.length === 0) {
                    const text = el.innerText ? el.innerText.trim() : "";
                    if (text === "助手 A" || text.toLowerCase() === "assistant a") {
                        window._arena_anchors.a = el;
                    } else if (text === "助手 B" || text.toLowerCase() === "assistant b") {
                        window._arena_anchors.b = el;
                    }
                }
            }
            return !!(window._arena_anchors.a && window._arena_anchors.b);
        })()
        """
        try:
            time.sleep(1.0)
            if not self.running:
                return
            with self.monitor.page_lock:
                if not self.monitor.page:
                    return
                locked = self.monitor.page.run_js(lock_js)
            print(f"[RevealPoll] Locked anchors: {locked}")
        except Exception as e:
            print(f"[RevealPoll] Lock anchors failed: {e}")
            return
            
        poll_count = 0
        max_polls = 120
        
        check_js = """
        (() => {
            if (!window._arena_anchors) return null;
            const elA = window._arena_anchors.a;
            const elB = window._arena_anchors.b;
            if (!elA || !elB) return null;
            
            const nameA = elA.innerText ? elA.innerText.trim() : "";
            const nameB = elB.innerText ? elB.innerText.trim() : "";
            
            const isRevealedA = nameA && nameA !== "助手 A" && !nameA.toLowerCase().includes("assistant a");
            const isRevealedB = nameB && nameB !== "助手 B" && !nameB.toLowerCase().includes("assistant b");
            
            if (isRevealedA && isRevealedB) {
                return { revealed: true, modelA: nameA, modelB: nameB };
            }
            return { revealed: false };
        })()
        """
        
        while self.running and poll_count < max_polls:
            time.sleep(0.5)
            poll_count += 1
            
            try:
                if not self.running:
                    break
                
                result = None
                with self.monitor.page_lock:
                    if not self.monitor.page:
                        break
                    result = self.monitor.page.run_js(check_js)
                
                # 如果刷新了网页导致锚点丢失，尝试重新锁定一次
                if result is None and self.running:
                    with self.monitor.page_lock:
                        if self.monitor.page:
                            self.monitor.page.run_js(lock_js)
                    continue
                
                if result and result.get("revealed"):
                    model_a = result["modelA"]
                    model_b = result["modelB"]
                    
                    self.api.auto_save_revealed_samples(self.prompt, model_a, self.resp_a, model_b, self.resp_b)
                    break
            except Exception as e:
                print(f"[RevealPoll] Error in poll loop: {e}")
                break


class ArenaEventFileMonitorThread:
    """从新测试版写出的 JSONL 事件文件接收 Arena 问答。"""
    POLL_INTERVAL = 0.5
    MAX_SEEN_EVENTS = 1000
    INITIAL_REPLAY_BYTES = 2 * 1024 * 1024
    RECENT_EVENT_REPLAY_SECONDS = 30 * 60

    def __init__(self, api_instance, event_path=None, auto_collect=False):
        self.api = api_instance
        self.event_path = os.path.abspath(event_path or get_default_arena_event_path())
        self.auto_collect = auto_collect
        self.running = False
        self.thread = None
        self._offset = None
        self._pending_text = ""
        self._start_at_end_on_first_open = os.path.exists(self.event_path)
        self._discard_partial_line_once = False
        self._initial_replay_cutoff = None
        self._seen_event_ids = set()
        self._seen_event_order = collections.deque()
        self._last_wait_log_at = 0.0
        self._last_idle_log_at = 0.0

    def start(self):
        self.running = True
        monitor_log("Session", "=" * 90)
        monitor_log("EventFile", f"启动事件文件监听: path={self.event_path}, auto_collect={self.auto_collect}")
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        monitor_log("EventFile", "收到停止事件文件监听请求")
        self.running = False

    def _remember_event_id(self, event_id):
        if not event_id:
            return False
        if event_id in self._seen_event_ids:
            return True
        self._seen_event_ids.add(event_id)
        self._seen_event_order.append(event_id)
        while len(self._seen_event_order) > self.MAX_SEEN_EVENTS:
            old_event_id = self._seen_event_order.popleft()
            self._seen_event_ids.discard(old_event_id)
        return False

    def _read_new_lines(self):
        if not os.path.exists(self.event_path):
            self._offset = None
            self._pending_text = ""
            self._start_at_end_on_first_open = False
            return None

        size = os.path.getsize(self.event_path)
        if self._offset is None:
            if self._start_at_end_on_first_open:
                self._offset = max(0, size - self.INITIAL_REPLAY_BYTES)
                self._discard_partial_line_once = self._offset > 0
                self._initial_replay_cutoff = time.time() - self.RECENT_EVENT_REPLAY_SECONDS
                mode = f"最近 {self.RECENT_EVENT_REPLAY_SECONDS // 60} 分钟事件回放"
            else:
                self._offset = 0
                mode = "开头"
            monitor_log("EventFile", f"事件文件已连接，从{mode}开始监听: size={size}, offset={self._offset}")
            self.api.notify_monitor_status(True, "● 已连接新测试版事件文件，等待新的 Arena 响应...")
            if self._offset >= size:
                return []

        if size < self._offset:
            monitor_log("EventFile", f"事件文件被截断或轮转，重置读取位置: old_offset={self._offset}, size={size}")
            self._offset = 0
            self._pending_text = ""

        if size == self._offset:
            return []

        with open(self.event_path, "r", encoding="utf-8", errors="replace") as f:
            f.seek(self._offset)
            if self._discard_partial_line_once:
                f.readline()
                self._discard_partial_line_once = False
            chunk = f.read()
            self._offset = f.tell()

        if not chunk:
            return []

        text = self._pending_text + chunk
        parts = text.splitlines(keepends=True)
        lines = []
        self._pending_text = ""
        for part in parts:
            if part.endswith("\n") or part.endswith("\r"):
                line = part.strip()
                if line:
                    lines.append(line)
            else:
                self._pending_text = part
        return lines

    def _process_event_line(self, line):
        try:
            event = json.loads(line)
        except Exception as e:
            monitor_log("EventFile", f"跳过无法解析的事件行: {e}; preview={line[:300]!r}")
            return

        if event.get("event") != "arena_response":
            return

        if self._initial_replay_cutoff is not None:
            try:
                event_ts = float(event.get("ts") or 0)
            except Exception:
                event_ts = 0
            if event_ts and event_ts < self._initial_replay_cutoff:
                return

        event_id = str(event.get("event_id") or "")
        if self._remember_event_id(event_id):
            monitor_log("EventFile", f"跳过重复事件: event_id={event_id}")
            return

        prompt = str(event.get("prompt") or "")
        resp_a = str(event.get("response_a") or "")
        resp_b = str(event.get("response_b") or "")
        if not (resp_a or resp_b):
            monitor_log("EventFile", f"跳过空回答事件: event_id={event_id or '-'}")
            return

        monitor_log(
            "EventFile",
            f"接收 Arena 事件: event_id={event_id or '-'} parser={event.get('parser_id') or '-'} "
            f"prompt_len={len(prompt)} resp_a_len={len(resp_a)} resp_b_len={len(resp_b)}"
        )
        if not prompt:
            monitor_log("EventFile", "本次事件没有 prompt，仍会推送回答用于手动核对")

        self.api.push_monitored_data(prompt, resp_a, resp_b)
        self.api.notify_monitor_status(True, f"● 已接收 Arena 响应：A {len(resp_a)} 字，B {len(resp_b)} 字")

        if self.auto_collect:
            model_a = str(event.get("model_id_a") or event.get("model_a") or "")
            model_b = str(event.get("model_id_b") or event.get("model_b") or "")
            if model_a and model_b:
                self.api.auto_save_revealed_samples(prompt, model_a, resp_a, model_b, resp_b)
            else:
                monitor_log("EventFile", "翻牌自动采样已开启，但事件中暂未包含 model_a/model_b，跳过自动入库")

    def _run(self):
        try:
            self.api.notify_monitor_status(True, "正在监听新测试版 Arena 事件文件...")
            while self.running:
                lines = self._read_new_lines()
                now = time.time()
                if lines is None:
                    if now - self._last_wait_log_at >= 5:
                        self._last_wait_log_at = now
                        monitor_log("EventFile", f"等待事件文件创建: {self.event_path}")
                        self.api.notify_monitor_status(True, f"● 等待新测试版事件文件: {self.event_path}")
                    time.sleep(self.POLL_INTERVAL)
                    continue

                if lines:
                    for line in lines:
                        if not self.running:
                            break
                        self._process_event_line(line)
                    if self._initial_replay_cutoff is not None:
                        self._initial_replay_cutoff = None
                elif now - self._last_idle_log_at >= 15:
                    self._last_idle_log_at = now
                    monitor_log("EventFile", "事件文件监听中，暂无新 Arena 响应")

                time.sleep(self.POLL_INTERVAL)
        except Exception as e:
            log_exception("EventFile", f"事件文件监听中断: {e}")
            self.api.notify_monitor_status(False, f"事件文件监听中断: {str(e)}")
            self.running = False
        finally:
            monitor_log("EventFile", "事件文件监听线程退出")
            self.running = False
            if getattr(self.api, "monitor", None) is self:
                self.api.monitor = None


class ArenaMonitorThread:
    INTERESTING_URL_HINTS = (
        "nextjs-api/stream",
        "/api/",
        "api/",
        "stream",
        "conversation",
        "chat",
        "complete",
        "completion",
        "generate",
        "battle",
        "arena",
    )
    TARGET_URL_HINTS = (
        "lmarena.ai",
        "arena.ai",
        "lmsys.org",
        "chat.lmsys.org",
    )
    TARGET_TITLE_HINTS = (
        "chatbot arena",
        "lmarena",
        "arena",
        "lmsys",
    )
    CONTROL_URL_HINTS = (
        "127.0.0.1:8199",
        "localhost:8199",
        "/static/tutorial/",
        "/controlled-browser-guide.html",
    )
    INTERNAL_URL_PREFIXES = (
        "about:",
        "chrome://",
        "edge://",
        "devtools://",
        "file://",
    )

    def __init__(self, api_instance, port=9222, auto_collect=False):
        self.api = api_instance
        self.port = port
        self.auto_collect = auto_collect
        self.running = False
        self.page = None
        self.thread = None
        self.reveal_poller = None
        self.page_lock = threading.Lock()  # 保护 page CDP 网络传输的互斥锁
        self._last_tab_signature = None
        self._last_idle_log_at = 0.0
        self._packet_count = 0

    def start(self):
        self.running = True
        monitor_log("Session", "=" * 90)
        monitor_log("Monitor", f"启动监听线程: port={self.port}, auto_collect={self.auto_collect}")
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        monitor_log("Monitor", "收到停止监听请求")
        self.running = False
        if self.reveal_poller:
            self.reveal_poller.stop()
        with self.page_lock:
            if self.page:
                try:
                    self.page.listen.stop()
                except Exception:
                    pass
                self.page = None

    def _log_tab_candidates(self, browser):
        try:
            tabs = browser.get_tabs() or []
        except Exception as e:
            log_exception("Tabs", f"读取浏览器标签失败: {e}")
            return []

        signature = tuple((self._tab_url(tab), self._tab_title(tab)) for tab in tabs)
        if signature != self._last_tab_signature:
            self._last_tab_signature = signature
            monitor_log("Tabs", f"当前浏览器标签数: {len(tabs)}")
            for idx, tab in enumerate(tabs):
                score, reason = self._score_tab(tab)
                title = self._tab_title(tab) or "-"
                url = self._tab_url(tab) or "-"
                monitor_log("Tabs", f"  #{idx} score={score} reason={reason} title={title} url={url}")
        return tabs

    def _packet_info(self, res):
        info = {
            "method": "",
            "url": "",
            "post_data": None,
            "resource_type": "",
            "status": "",
            "mime_type": "",
        }
        try:
            req = getattr(res, "request", None)
            if req:
                info["method"] = str(getattr(req, "method", "") or "")
                info["url"] = str(getattr(req, "url", "") or "")
                try:
                    info["post_data"] = getattr(req, "postData", None)
                except Exception:
                    info["post_data"] = None
        except Exception as e:
            monitor_log("Packet", f"读取 request 信息失败: {e}")

        try:
            info["resource_type"] = str(getattr(res, "resourceType", "") or getattr(res, "_resource_type", "") or "")
        except Exception:
            pass

        try:
            resp = getattr(res, "response", None)
            if resp:
                info["status"] = str(getattr(resp, "status", "") or "")
                info["mime_type"] = str(getattr(resp, "mimeType", "") or "")
        except Exception:
            pass

        return info

    def _should_process_packet(self, info):
        url_l = self._norm_text(info.get("url"))
        method_l = self._norm_text(info.get("method"))
        resource_l = self._norm_text(info.get("resource_type"))
        mime_l = self._norm_text(info.get("mime_type"))
        post_data = info.get("post_data")

        if post_data:
            return True, "has_post_data"
        if method_l in ("post", "put", "patch"):
            return True, f"method:{method_l}"
        if resource_l in ("xhr", "fetch", "eventsource"):
            return True, f"resource:{resource_l}"
        if "text/event-stream" in mime_l:
            return True, "mime:event-stream"
        for hint in self.INTERESTING_URL_HINTS:
            if hint in url_l:
                return True, f"url:{hint}"
        return False, "not_candidate"

    @staticmethod
    def _norm_text(value):
        return str(value or "").strip().lower()

    def _tab_url(self, tab):
        try:
            return str(getattr(tab, "url", "") or "").strip()
        except Exception:
            return ""

    def _tab_title(self, tab):
        try:
            return str(getattr(tab, "title", "") or "").strip()
        except Exception:
            return ""

    def _is_internal_tab(self, url, title):
        url_l = self._norm_text(url)
        title_l = self._norm_text(title)
        if not url_l and not title_l:
            return True
        if any(url_l.startswith(prefix) for prefix in self.INTERNAL_URL_PREFIXES):
            return True
        merged = f"{url_l} {title_l}"
        return any(hint in merged for hint in self.CONTROL_URL_HINTS)

    def _score_tab(self, tab):
        url = self._tab_url(tab)
        title = self._tab_title(tab)
        url_l = self._norm_text(url)
        title_l = self._norm_text(title)

        if self._is_internal_tab(url, title):
            return 0, "internal"

        score = 0
        reasons = []

        for hint in self.TARGET_URL_HINTS:
            if hint in url_l:
                score += 100
                reasons.append(f"url:{hint}")

        for hint in self.TARGET_TITLE_HINTS:
            if hint in title_l:
                score += 50
                reasons.append(f"title:{hint}")

        if "arena" in title_l:
            score += 20
            reasons.append("title:arena")

        if "arena" in url_l:
            score += 10
            reasons.append("url:arena")

        if url_l and not title_l:
            score += 1

        return score, ",".join(reasons) if reasons else "generic"

    def _describe_tab(self, tab):
        title = self._tab_title(tab)
        url = self._tab_url(tab)
        label = title or url or "未知标签页"
        if len(label) > 90:
            label = label[:87] + "..."
        return label

    def _pick_monitor_tab(self, browser):
        tabs = self._log_tab_candidates(browser)

        scored_tabs = []
        fallback_tabs = []

        for tab in tabs:
            score, reason = self._score_tab(tab)
            if score > 0:
                scored_tabs.append((score, reason, tab))
            else:
                url = self._tab_url(tab)
                title = self._tab_title(tab)
                if not self._is_internal_tab(url, title) and url and self._norm_text(url) != "about:blank":
                    fallback_tabs.append(tab)

        if scored_tabs:
            scored_tabs.sort(key=lambda item: item[0], reverse=True)
            best_score, best_reason, best_tab = scored_tabs[0]
            monitor_log("Tabs", f"选中目标标签: score={best_score}, reason={best_reason}, tab={self._describe_tab(best_tab)}")
            return best_tab

        if len(fallback_tabs) == 1:
            tab = fallback_tabs[0]
            monitor_log("Tabs", f"使用唯一可见标签页作为监听目标: {self._describe_tab(tab)}")
            return tab

        return None

    def process_response(self, res):
        """后台线程异步等待流完成，提取数据并解析"""
        try:
            info = self._packet_info(res)
            should_process, reason = self._should_process_packet(info)
            self._packet_count += 1
            if should_process:
                monitor_log(
                    "Packet",
                    f"候选响应 #{self._packet_count}: reason={reason} method={info['method'] or '-'} "
                    f"status={info['status'] or '-'} type={info['resource_type'] or '-'} "
                    f"mime={info['mime_type'] or '-'} url={info['url'] or '-'}"
                )
            elif self._packet_count <= 20 or self._packet_count % 100 == 0:
                monitor_log(
                    "Packet",
                    f"跳过响应 #{self._packet_count}: method={info['method'] or '-'} "
                    f"type={info['resource_type'] or '-'} url={info['url'] or '-'}"
                )
                return
            else:
                return

            post_data = info.get("post_data")
            raw_body = None

            if post_data:
                preview = str(post_data)
                monitor_log("Packet", f"postData 长度={len(preview)} 预览={preview[:500]!r}")
            # 流式协议支持
            if getattr(res, '_stream_enabled', False):
                monitor_log("Packet", "检测到流式响应，开始等待完整文本")
                # 循环等待 stream['complete'] = True
                timeout_limit = 90
                start_time = time.time()
                while time.time() - start_time < timeout_limit and self.running:
                    stream = getattr(res, '_stream', None)
                    if stream and stream.get('complete'):
                        break
                    time.sleep(0.1)
                
                stream = getattr(res, '_stream', None)
                raw_body = stream.get('fullText') if stream else ""
                monitor_log("Packet", f"流式文本长度: {len(raw_body or '')}")
            else:
                # 普通响应通过 CDP 获取 response.body
                with self.page_lock:
                    if not self.page:
                        return
                    try:
                        raw_body = res.response.body
                        monitor_log("Packet", f"普通响应体长度: {len(raw_body or '')}")
                    except Exception as e:
                        monitor_log("Packet", f"读取非流响应体失败: {e}")
                        return

            if raw_body:
                monitor_log("Packet", f"响应体预览={str(raw_body)[:500]!r}")
            
            prompt = extract_prompt_from_payload(post_data)
            resp_a, resp_b = parse_lmarena_stream(raw_body)
            monitor_log(
                "Parse",
                f"prompt_len={len(prompt or '')} resp_a_len={len(resp_a or '')} resp_b_len={len(resp_b or '')}"
            )
            
            if prompt and (resp_a or resp_b):
                monitor_log("Data", f"解析成功，准备推送: prompt={prompt[:60]!r}")
                self.api.push_monitored_data(prompt, resp_a, resp_b)
                
                if self.auto_collect:
                    monitor_log("Reveal", "auto_collect 已开启，启动翻牌轮询")
                    if self.reveal_poller:
                        self.reveal_poller.stop()
                    self.reveal_poller = ModelRevealPollThread(self.api, self, prompt, resp_a, resp_b)
                    self.reveal_poller.start()
            else:
                monitor_log("Parse", "本次响应未提取到有效 prompt/回答，已忽略")
        except Exception as e:
            log_exception("Monitor", f"process_response 发生错误: {e}")

    def _run(self):
        try:
            # 导入前先应用内存 Patch
            try:
                patch_drissionpage_in_memory()
            except Exception as pe:
                log_exception("Patch", f"Patch DrissionPage failed: {pe}")

            from DrissionPage import Chromium, ChromiumOptions
            import socket
            import time
            
            monitor_log("Monitor", f"准备连接本地 Chrome 调试端口: 127.0.0.1:{self.port}")
            self.api.notify_monitor_status(True, f"正在连接本地 Chrome 调试端口 {self.port}...")
            
            def check_port(p):
                try:
                    with socket.create_connection(("127.0.0.1", int(p)), timeout=0.3):
                        return True
                except Exception:
                    return False
            
            wait_deadline = time.time() + 30.0
            while self.running and not check_port(self.port):
                if time.time() >= wait_deadline:
                    monitor_log("Monitor", f"等待调试端口超时: port={self.port}")
                    self.api.notify_monitor_status(
                        False,
                        f"❌ 未检测到调试端口 {self.port}。请先启动新测试版项目，或确认浏览器已用 --remote-debugging-port={self.port} 打开。"
                    )
                    self.running = False
                    return
                self.api.notify_monitor_status(True, f"正在等待调试端口 {self.port} 就绪...")
                time.sleep(0.5)

            if not self.running:
                monitor_log("Monitor", "监听线程在端口等待阶段被停止")
                return

            monitor_log("Monitor", f"调试端口已开放: 127.0.0.1:{self.port}")
            
            co = ChromiumOptions()
            co.set_address(f"127.0.0.1:{self.port}")
            co.existing_only()
            
            try:
                with self.page_lock:
                    browser = Chromium(co)
                monitor_log("Monitor", "DrissionPage 已连接到现有 Chromium 实例")
            except Exception as connect_err:
                log_exception("Monitor", f"DrissionPage 连接失败: {connect_err}")
                self.api.notify_monitor_status(False, f"❌ 无法连接。请确保 Chrome 浏览器已使用调试参数启动：\nchrome.exe --remote-debugging-port={self.port}\n原因: {str(connect_err)}")
                self.running = False
                return

            target_tab = None
            selection_deadline = time.time() + 15.0
            waiting_for_tab_notice = False
            while self.running and target_tab is None:
                try:
                    target_tab = self._pick_monitor_tab(browser)
                except Exception as pick_err:
                    log_exception("Tabs", f"选择标签页失败: {pick_err}")
                    target_tab = None

                if target_tab is None:
                    if time.time() >= selection_deadline:
                        try:
                            target_tab = browser.get_tabs()[0]
                            monitor_log("Tabs", f"超时后回退到首个可见标签页: {self._describe_tab(target_tab)}")
                        except Exception as fallback_err:
                            monitor_log("Tabs", f"无法回退到首个标签页: {fallback_err}")
                            target_tab = None
                    if target_tab is not None:
                        break
                    if not waiting_for_tab_notice:
                        monitor_log("Tabs", "已连接浏览器，但尚未找到可识别的 Arena 目标标签页")
                        self.api.notify_monitor_status(True, "● 已连接浏览器，正在等待打开 Arena 页面...")
                        waiting_for_tab_notice = True
                    time.sleep(0.5)
                    continue
                break

            if not self.running:
                return
            
            with self.page_lock:
                self.page = target_tab
                self.page.listen._reuse_driver = True  # 声明复用已有的 CDP driver 调试会话，避免冲突
                monitor_log("Listen", f"准备启动网络监听: tab={self._describe_tab(target_tab)}")
                self.page.listen.start()
                monitor_log("Listen", "网络监听已启动: 全量请求模式")
            self.api.notify_monitor_status(True, f"● 已接管 {self._describe_tab(target_tab)}，正在监听网络流...")
            
            while self.running:
                res = None
                with self.page_lock:
                    if not self.page:
                        break
                    res = self.page.listen.wait(timeout=0.2)
                
                if not res or not self.running:
                    now = time.time()
                    if now - self._last_idle_log_at >= 10:
                        self._last_idle_log_at = now
                        monitor_log("Listen", f"监听中，暂无候选网络响应。已看到响应数={self._packet_count}")
                    continue
                
                # 开启新线程异步等待和解析，从而避免阻塞 wait 循环
                threading.Thread(target=self.process_response, args=(res,), daemon=True).start()
                    
        except ImportError:
            log_exception("Monitor", "缺少 DrissionPage 依赖")
            self.api.notify_monitor_status(False, "缺少 DrissionPage 依赖，请在终端中运行 build_exe 脚本重新打包。")
            self.running = False
        except Exception as e:
            log_exception("Monitor", f"监听中断: {e}")
            self.api.notify_monitor_status(False, f"监听中断: {str(e)}")
            self.running = False
        finally:
            monitor_log("Monitor", "监听线程退出，开始清理")
            self.running = False
            with self.page_lock:
                if self.page:
                    try:
                        self.page.listen.stop()
                    except Exception:
                        pass
                    self.page = None
            if self.reveal_poller:
                self.reveal_poller.stop()
                self.reveal_poller = None
            self.api.monitor = None

class ArenaDetectorApi:
    def __init__(self):
        self.current_dir = ""
        self.dataset = []
        self.monitor = None
        self.auto_collect_enabled = False
        self.db_lock = threading.Lock()  # 对数据集列表与磁盘文件的读写进行同步保护的互斥锁
        self.default_fingerprints = {
            "豆包": ["字节跳动", "豆包", "doubao", "bytedance", "coze"],
            "ChatGPT": ["openai", "chatgpt", "gpt-4o", "gpt-4", "gpt-3.5", "gpt-4o-mini", "chatgpt-4o"],
            "Claude": ["anthropic", "claude-3-5", "claude-3", "sonnet", "haiku", "opus", "claude 3.5"],
            "Gemini": ["google", "gemini", "谷歌", "gemini-1.5", "gemini-pro", "gemini-flash"],
            "Kimi": ["moonshot", "月之暗面", "kimi", "kimi.ai"],
            "DeepSeek": ["deepseek", "深度求索", "deepseek-coder", "deepseek-chat"],
            "文心一言": ["百度", "文心", "ernie", "yiyan"],
            "通义千问": ["阿里", "通义", "千问", "qwen"],
            "腾讯元宝": ["腾讯", "混元", "hunyuan", "元宝"]
        }

    # ================= 窗口与托盘控制 API =================

    def resize_window(self, mode):
        try:
            if not webview.windows:
                return {"success": False, "error": "窗口尚未创建"}
            window = webview.windows[0]
            if mode == 'compact':
                window.resize(400, 580)
            elif mode == 'expanded':
                window.resize(1100, 750)
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def show_window(self, mode="compact"):
        try:
            if not webview.windows:
                return {"success": False, "error": "窗口尚未创建"}
            window = webview.windows[0]
            window.show()
            window.restore()
            self.resize_window(mode)
            mode_esc = json.dumps(mode if mode in ("compact", "expanded") else "compact")
            try:
                window.evaluate_js(f"setWindowModeFromNative({mode_esc})")
            except Exception as e:
                monitor_log("Window", f"同步窗口模式失败: {e}")
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def hide_to_tray(self):
        try:
            if not webview.windows:
                return {"success": False, "error": "窗口尚未创建"}
            webview.windows[0].hide()
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def minimize_window(self):
        try:
            if not webview.windows:
                return {"success": False, "error": "窗口尚未创建"}
            webview.windows[0].minimize()
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def close_app(self):
        try:
            self.stop_auto_monitor()
            stop_system_tray()
            if webview.windows:
                webview.windows[0].destroy()
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _find_chrome_path(self):
        paths = [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe")
        ]
        for p in paths:
            if os.path.exists(p):
                return p
        
        try:
            import winreg
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe")
            path, _ = winreg.QueryValueEx(key, "")
            if os.path.exists(path):
                return path
        except Exception:
            pass
        return None

    def launch_debug_chrome(self, port=9222):
        try:
            chrome_path = self._find_chrome_path()
            if not chrome_path:
                return {"success": False, "error": "未在系统中找到 Chrome 安装路径，请尝试手动启动。"}
            
            # 使用隔离的用户数据目录，确保可以实现多开，且不会与普通已运行的 Chrome 冲突
            user_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chrome_debug_profile")
            user_dir = user_dir.replace('\\', '/')
            
            import subprocess
            args = [
                chrome_path,
                f"--remote-debugging-port={port}",
                f"--user-data-dir={user_dir}",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-backgrounding-occluded-windows",
                "--disable-background-timer-throttling",
                "--disable-renderer-backgrounding",
                "about:blank"
            ]
            subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ================= 自动本地存储替代 LocalStorage API =================

    def get_last_workspace(self):
        config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "global_config.json")
        if os.path.exists(config_path):
            try:
                with open(config_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    return data.get("last_workspace", "")
            except Exception:
                pass
        return ""

    def save_last_workspace(self, workspace_path):
        config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "global_config.json")
        try:
            with open(config_path, 'w', encoding='utf-8') as f:
                json.dump({"last_workspace": workspace_path}, f, ensure_ascii=False, indent=2)
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def load_settings(self, dir_path):
        if not dir_path or not os.path.isdir(dir_path):
            return {"success": False, "error": "目录不存在"}
        file_path = os.path.join(dir_path.replace('\\', '/'), "arena_settings.json")
        fingerprints = self.default_fingerprints
        if os.path.exists(file_path):
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    settings = json.load(f)
                    fingerprints = settings.get("fingerprints", self.default_fingerprints)
            except Exception:
                pass
        return {"success": True, "fingerprints": fingerprints}

    def save_settings(self, dir_path, fingerprints):
        if not dir_path or not os.path.isdir(dir_path):
            return {"success": False, "error": "目录不存在"}
        file_path = os.path.join(dir_path.replace('\\', '/'), "arena_settings.json")
        try:
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump({"fingerprints": fingerprints}, f, ensure_ascii=False, indent=2)
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ================= 自动监听网络与翻牌采样 API =================

    def start_auto_monitor(self, port=9222, auto_collect=False):
        backend = get_arena_monitor_backend()
        monitor_log("API", f"start_auto_monitor 调用: backend={backend}, port={port}, auto_collect={auto_collect}")
        self.auto_collect_enabled = auto_collect
        if self.monitor and self.monitor.running:
            self.monitor.auto_collect = auto_collect
            monitor_log("API", "监听线程已在运行，仅更新 auto_collect")
            return {"success": True}

        if backend in ("browser", "cdp", "legacy"):
            self.monitor = ArenaMonitorThread(self, port=port, auto_collect=auto_collect)
        else:
            self.monitor = ArenaEventFileMonitorThread(
                self,
                event_path=get_default_arena_event_path(),
                auto_collect=auto_collect,
            )
        self.monitor.start()
        return {"success": True}

    def stop_auto_monitor(self):
        monitor_log("API", "stop_auto_monitor 调用")
        if self.monitor:
            self.monitor.stop()
            self.monitor = None
        self.notify_monitor_status(False, "监听已关闭")
        return {"success": True}

    def update_auto_collect(self, enabled):
        monitor_log("API", f"update_auto_collect 调用: enabled={enabled}")
        self.auto_collect_enabled = enabled
        if self.monitor:
            self.monitor.auto_collect = enabled
        return {"success": True}

    def push_monitored_data(self, prompt, resp_a, resp_b):
        try:
            if not webview.windows:
                monitor_log("API", "推送数据失败: webview.windows 为空")
                return
            window = webview.windows[0]
            prompt_esc = json.dumps(prompt)
            resp_a_esc = json.dumps(resp_a)
            resp_b_esc = json.dumps(resp_b)
            monitor_log("API", f"推送监听数据到 UI: prompt_len={len(prompt or '')}, resp_a_len={len(resp_a or '')}, resp_b_len={len(resp_b or '')}")
            window.evaluate_js(f"onReceiveMonitorData({prompt_esc}, {resp_a_esc}, {resp_b_esc})")
        except Exception as e:
            log_exception("API", f"推送数据失败: {e}")

    def notify_monitor_status(self, is_active, message):
        monitor_log("Status", f"is_active={is_active} message={message}")
        update_tray_status(is_active)
        try:
            if not webview.windows:
                monitor_log("Status", "推送状态失败: webview.windows 为空")
                return
            window = webview.windows[0]
            msg_esc = json.dumps(message)
            window.evaluate_js(f"onReceiveMonitorStatus({1 if is_active else 0}, {msg_esc})")
        except Exception as e:
            log_exception("Status", f"推送状态失败: {e}")

    def auto_save_revealed_samples(self, prompt, model_a, resp_a, model_b, resp_b):
        with self.db_lock:
            if not self.current_dir or not os.path.isdir(self.current_dir):
                monitor_log("AutoCollect", f"自动采样跳过: 工作区未加载或不存在 current_dir={self.current_dir!r}")
                return

            raw_model_a = str(model_a or "").strip()
            raw_model_b = str(model_b or "").strip()
            model_a = resolve_arena_model_name(raw_model_a)
            model_b = resolve_arena_model_name(raw_model_b)
            monitor_log(
                "AutoCollect",
                f"准备保存翻牌采样: model_a={model_a!r}, model_b={model_b!r}, "
                f"raw_model_a={raw_model_a!r}, raw_model_b={raw_model_b!r}, "
                f"prompt_len={len(prompt or '')}, resp_a_len={len(resp_a or '')}, resp_b_len={len(resp_b or '')}"
            )

            def already_has_sample(model, response):
                for item in self.dataset:
                    if (
                        str(item.get("prompt") or "") == str(prompt or "")
                        and str(item.get("model") or "") == str(model or "")
                        and str(item.get("response") or "") == str(response or "")
                    ):
                        return True
                return False
                
            samples_to_add = []
            if not already_has_sample(model_a, resp_a):
                samples_to_add.append({
                    "id": int(time.time() * 1000),
                    "prompt": prompt,
                    "model": model_a,
                    "model_id": raw_model_a if raw_model_a and raw_model_a != model_a else "",
                    "response": resp_a,
                    "tags": ["自动收集"]
                })
            else:
                monitor_log("AutoCollect", f"跳过重复采样: model={model_a!r}, side=A")

            time.sleep(0.01)

            if not already_has_sample(model_b, resp_b):
                samples_to_add.append({
                    "id": int(time.time() * 1000),
                    "prompt": prompt,
                    "model": model_b,
                    "model_id": raw_model_b if raw_model_b and raw_model_b != model_b else "",
                    "response": resp_b,
                    "tags": ["自动收集"]
                })
            else:
                monitor_log("AutoCollect", f"跳过重复采样: model={model_b!r}, side=B")

            if not samples_to_add:
                monitor_log("AutoCollect", "本次翻牌采样已存在，未重复写入")
                return

            self.dataset.extend(samples_to_add)
            
            file_path = os.path.join(self.current_dir, "arena_dataset.json")
            try:
                with open(file_path, 'w', encoding='utf-8') as f:
                    json.dump(self.dataset, f, ensure_ascii=False, indent=2)
                monitor_log("AutoCollect", f"自动采样已保存: file={file_path}, total={len(self.dataset)}")
                
                if webview.windows:
                    window = webview.windows[0]
                    window.evaluate_js(f"onAutoCollectSaved({json.dumps(model_a)}, {json.dumps(model_b)})")
            except Exception as e:
                print(f"[API] 自动采样保存失败: {e}")

    # ================= 数据集管理 API =================

    def select_directory(self):
        try:
            if not webview.windows:
                return {"success": False, "error": "窗口尚未创建"}
            window = webview.windows[0]
            result = window.create_file_dialog(webview.FOLDER_DIALOG)
            if result:
                dir_path = result[0].replace('\\', '/')
                return {"success": True, "dir_path": dir_path}
            return {"success": False, "error": "未选择任何目录"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _dataset_file_path(self, dir_path):
        return os.path.join(dir_path.replace('\\', '/'), "arena_dataset.json")

    def _write_dataset_locked(self, file_path):
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(self.dataset, f, ensure_ascii=False, indent=2)

    def _dialog_path(self, result):
        if not result:
            return ""
        if isinstance(result, (list, tuple)):
            return str(result[0]).replace('\\', '/') if result else ""
        return str(result).replace('\\', '/')

    def _normalize_sample_tags(self, tags):
        if isinstance(tags, str):
            return [t.strip() for t in tags.split(",") if t.strip()]
        if isinstance(tags, list):
            return [str(t).strip() for t in tags if str(t).strip()]
        return []

    def _next_unique_sample_id(self, preferred_id, used_ids):
        try:
            sample_id = int(preferred_id)
        except Exception:
            sample_id = 0
        if sample_id <= 0 or sample_id in used_ids:
            sample_id = int(time.time() * 1000)
            while sample_id in used_ids:
                sample_id += 1
        used_ids.add(sample_id)
        return sample_id

    def _normalize_imported_samples(self, raw_data):
        raw_items = raw_data
        if isinstance(raw_data, dict):
            raw_items = raw_data.get("samples") or raw_data.get("data") or raw_data.get("dataset") or []
        if not isinstance(raw_items, list):
            raise ValueError("导入文件必须是 JSON 数组，或包含 samples/data/dataset 字段的对象")

        normalized = []
        used_ids = set()
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            prompt = str(item.get("prompt") or "").strip()
            model = str(item.get("model") or "").strip()
            response = str(item.get("response") or "").strip()
            if not prompt or not model or not response:
                continue

            sample = dict(item)
            sample["id"] = self._next_unique_sample_id(sample.get("id"), used_ids)
            sample["prompt"] = prompt
            sample["model"] = resolve_arena_model_name(model)
            sample["response"] = response
            sample["tags"] = self._normalize_sample_tags(sample.get("tags"))
            if model and sample["model"] != model:
                sample.setdefault("model_id", model)
            return_model_id = str(sample.get("model_id") or "").strip()
            if return_model_id:
                sample["model_id"] = return_model_id
            normalized.append(sample)
        return normalized

    def export_samples(self, dir_path):
        if not dir_path or not os.path.isdir(dir_path):
            return {"success": False, "error": "目录不存在或无效"}
        try:
            if not webview.windows:
                return {"success": False, "error": "窗口尚未创建"}
            window = webview.windows[0]
            filename = f"arena_dataset_export_{time.strftime('%Y%m%d_%H%M%S')}.json"
            result = window.create_file_dialog(
                webview.SAVE_DIALOG,
                directory=dir_path,
                save_filename=filename,
                file_types=("JSON Files (*.json)", "All files (*.*)"),
            )
            file_path = self._dialog_path(result)
            if not file_path:
                return {"success": False, "error": "未选择导出位置"}
            if not os.path.splitext(file_path)[1]:
                file_path += ".json"

            with self.db_lock:
                self.current_dir = dir_path.replace('\\', '/')
                data = list(self.dataset)

            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            return {"success": True, "path": file_path, "count": len(data)}
        except Exception as e:
            return {"success": False, "error": f"导出失败: {str(e)}"}

    def import_samples(self, dir_path):
        if not dir_path or not os.path.isdir(dir_path):
            return {"success": False, "error": "目录不存在或无效"}
        try:
            if not webview.windows:
                return {"success": False, "error": "窗口尚未创建"}
            window = webview.windows[0]
            result = window.create_file_dialog(
                webview.OPEN_DIALOG,
                directory=dir_path,
                file_types=("JSON Files (*.json)", "All files (*.*)"),
            )
            import_path = self._dialog_path(result)
            if not import_path:
                return {"success": False, "error": "未选择导入文件"}

            with open(import_path, 'r', encoding='utf-8') as f:
                raw_data = json.load(f)
            imported_samples = self._normalize_imported_samples(raw_data)
            if not imported_samples:
                return {"success": False, "error": "导入文件中没有有效采样记录"}

            with self.db_lock:
                self.current_dir = dir_path.replace('\\', '/')
                file_path = self._dataset_file_path(self.current_dir)
                existing_keys = {
                    (
                        str(item.get("prompt") or ""),
                        str(item.get("model") or ""),
                        str(item.get("response") or ""),
                    )
                    for item in self.dataset
                    if isinstance(item, dict)
                }
                used_ids = {
                    int(item.get("id"))
                    for item in self.dataset
                    if isinstance(item, dict) and str(item.get("id") or "").isdigit()
                }

                added = 0
                skipped = 0
                for sample in imported_samples:
                    key = (
                        str(sample.get("prompt") or ""),
                        str(sample.get("model") or ""),
                        str(sample.get("response") or ""),
                    )
                    if key in existing_keys:
                        skipped += 1
                        continue
                    sample["id"] = self._next_unique_sample_id(sample.get("id"), used_ids)
                    self.dataset.append(sample)
                    existing_keys.add(key)
                    added += 1

                if added:
                    self._write_dataset_locked(file_path)
                return {
                    "success": True,
                    "data": self.dataset,
                    "added": added,
                    "skipped": skipped,
                    "path": import_path,
                }
        except Exception as e:
            return {"success": False, "error": f"导入失败: {str(e)}"}

    def _migrate_dataset_model_names(self, file_path):
        changed = False
        for item in self.dataset:
            if not isinstance(item, dict):
                continue
            raw_model = str(item.get("model") or "").strip()
            if not raw_model:
                continue
            resolved_model = resolve_arena_model_name(raw_model)
            if resolved_model and resolved_model != raw_model:
                item.setdefault("model_id", raw_model)
                item["model"] = resolved_model
                changed = True

        if not changed:
            return

        try:
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(self.dataset, f, ensure_ascii=False, indent=2)
            monitor_log("ModelMap", f"已迁移采样库模型名: file={file_path}, total={len(self.dataset)}")
        except Exception as e:
            monitor_log("ModelMap", f"采样库模型名迁移写入失败: file={file_path}, error={e}")

    def load_dataset(self, dir_path):
        if not dir_path or not os.path.isdir(dir_path):
            return {"success": False, "error": "目录不存在或无效"}
        with self.db_lock:
            self.current_dir = dir_path.replace('\\', '/')
            file_path = os.path.join(self.current_dir, "arena_dataset.json")
            if os.path.exists(file_path):
                try:
                    with open(file_path, 'r', encoding='utf-8') as f:
                        self.dataset = json.load(f)
                except Exception as e:
                    return {"success": False, "error": f"读取数据文件失败: {str(e)}"}
            else:
                self.dataset = []
            self._migrate_dataset_model_names(file_path)
            return {"success": True, "data": self.dataset}

    def save_sample(self, dir_path, sample):
        if not dir_path or not os.path.isdir(dir_path):
            return {"success": False, "error": "目录不存在或无效"}
        with self.db_lock:
            self.current_dir = dir_path.replace('\\', '/')
            file_path = os.path.join(self.current_dir, "arena_dataset.json")

            if "id" not in sample or not sample["id"]:
                sample["id"] = int(time.time() * 1000)
            
            if isinstance(sample.get("tags"), str):
                sample["tags"] = [t.strip() for t in sample["tags"].split(",") if t.strip()]

            existing_idx = -1
            for idx, item in enumerate(self.dataset):
                if item.get("id") == sample["id"]:
                    existing_idx = idx
                    break

            if existing_idx != -1:
                self.dataset[existing_idx] = sample
            else:
                self.dataset.append(sample)

            try:
                with open(file_path, 'w', encoding='utf-8') as f:
                    json.dump(self.dataset, f, ensure_ascii=False, indent=2)
                return {"success": True, "data": self.dataset}
            except Exception as e:
                return {"success": False, "error": f"保存文件失败: {str(e)}"}

    def delete_sample(self, dir_path, sample_id):
        if not dir_path or not os.path.isdir(dir_path):
            return {"success": False, "error": "目录不存在或无效"}
        with self.db_lock:
            self.current_dir = dir_path.replace('\\', '/')
            file_path = os.path.join(self.current_dir, "arena_dataset.json")

            self.dataset = [item for item in self.dataset if item.get("id") != sample_id]

            try:
                with open(file_path, 'w', encoding='utf-8') as f:
                    json.dump(self.dataset, f, ensure_ascii=False, indent=2)
                return {"success": True, "data": self.dataset}
            except Exception as e:
                return {"success": False, "error": f"删除失败: {str(e)}"}

    def predict_models(self, prompt, response_a, response_b, settings=None):
        with self.db_lock:
            if not self.dataset:
                return {
                    "success": False, 
                    "error": "当前工作区数据集为空，请先录入一些历史采样数据！"
                }
            dataset_copy = list(self.dataset)
        
        if not settings:
            settings = {
                "prompt_similarity_weight": 0.3,
                "response_similarity_weight": 0.5,
                "fingerprint_weight": 0.2,
                "similarity_threshold": 0.6
            }
        
        w_prompt = float(settings.get("prompt_similarity_weight", 0.3))
        w_resp = float(settings.get("response_similarity_weight", 0.5))
        w_finger = float(settings.get("fingerprint_weight", 0.2))
        sim_threshold = float(settings.get("similarity_threshold", 0.6))
        
        fingerprints_dict = settings.get("fingerprints", self.default_fingerprints)
        dataset_models = sorted({
            str(sample.get("model") or "").strip()
            for sample in dataset_copy
            if str(sample.get("model") or "").strip()
        })
        family_aliases = {
            "ChatGPT": ["chatgpt", "openai", "gpt-", "gpt.", "o1", "o3", "o4"],
            "Claude": ["claude", "anthropic"],
            "Gemini": ["gemini", "google"],
            "Kimi": ["kimi", "moonshot"],
            "DeepSeek": ["deepseek"],
            "通义千问": ["qwen", "通义", "千问"],
            "豆包": ["doubao", "豆包", "bytedance", "字节"],
            "文心一言": ["ernie", "文心", "百度"],
            "腾讯元宝": ["hunyuan", "混元", "腾讯"],
        }

        for family_name, keywords in fingerprints_dict.items():
            aliases = family_aliases.setdefault(family_name, [])
            aliases.append(str(family_name).lower())
            for keyword in keywords:
                keyword_lower = str(keyword or "").strip().lower()
                if keyword_lower and len(keyword_lower) >= 3:
                    aliases.append(keyword_lower)

        def detect_model_family(model_name):
            model_lower = str(model_name or "").strip().lower()
            if not model_lower:
                return ""
            for family_name, aliases in family_aliases.items():
                for alias in aliases:
                    alias_lower = str(alias or "").strip().lower()
                    if alias_lower and alias_lower in model_lower:
                        return family_name
            return ""

        family_to_concrete_models = collections.defaultdict(list)
        for model_name in dataset_models:
            family_name = detect_model_family(model_name)
            if family_name and model_name != family_name:
                family_to_concrete_models[family_name].append(model_name)

        family_identity_terms = {
            "ChatGPT": ["chatgpt", "openai", "gpt"],
            "Claude": ["claude", "anthropic"],
            "Gemini": ["gemini", "google"],
            "Kimi": ["kimi", "moonshot", "月之暗面"],
            "DeepSeek": ["deepseek", "深度求索"],
            "通义千问": ["qwen", "通义", "千问", "阿里"],
            "豆包": ["doubao", "豆包", "字节跳动", "bytedance"],
            "文心一言": ["ernie", "文心", "百度"],
            "腾讯元宝": ["hunyuan", "混元", "腾讯"],
        }

        def has_identity_context(text_lower, term):
            term_lower = str(term or "").strip().lower()
            if not term_lower or term_lower not in text_lower:
                return False
            identity_markers = (
                "我是", "我叫", "模型", "由", "开发", "基于", "来自",
                "i am", "i'm", "im ", "as ", "model", "developed by", "built by", "from ", "by ",
            )
            return any(marker in text_lower for marker in identity_markers)

        # 1. 查找相似的历史 Prompt 样本
        matched_samples = []
        for sample in dataset_copy:
            s_prompt = sample.get("prompt") or ""
            cos_p = cosine_similarity(prompt, s_prompt, n=2)
            seq_p = sequence_similarity(prompt, s_prompt)
            p_sim = (cos_p * 0.5) + (seq_p * 0.5)
            
            if p_sim >= sim_threshold:
                matched_samples.append({
                    "sample": sample,
                    "prompt_similarity": p_sim
                })
        
        matched_samples.sort(key=lambda x: x["prompt_similarity"], reverse=True)

        # 2. 对 A 和 B 进行评分
        score_a = collections.defaultdict(float)
        score_b = collections.defaultdict(float)
        evidence_a = []
        evidence_b = []
        max_history_evidence = 5
        max_total_evidence = 8

        if matched_samples:
            best_match = matched_samples[0]
            best_sim_pct = int(best_match["prompt_similarity"] * 100)
            evidence_a.append(f"🔍 找到最相似的历史问题 (相似度 {best_sim_pct}%)：\"{best_match['sample']['prompt'][:30]}...\"")
            evidence_b.append(f"🔍 找到最相似的历史问题 (相似度 {best_sim_pct}%)：\"{best_match['sample']['prompt'][:30]}...\"")
            
            model_max_sim_a = collections.defaultdict(float)
            model_max_sim_b = collections.defaultdict(float)
            model_sim_sample_a = {}
            model_sim_sample_b = {}

            for item in matched_samples:
                sample = item["sample"]
                p_sim = item["prompt_similarity"]
                model_name = sample.get("model") or "未知"
                history_resp = sample.get("response") or ""

                cos_r_a = cosine_similarity(response_a, history_resp, n=2)
                seq_r_a = sequence_similarity(response_a, history_resp)
                r_sim_a = (cos_r_a * 0.5) + (seq_r_a * 0.5)

                cos_r_b = cosine_similarity(response_b, history_resp, n=2)
                seq_r_b = sequence_similarity(response_b, history_resp)
                r_sim_b = (cos_r_b * 0.5) + (seq_r_b * 0.5)

                weighted_sim_a = r_sim_a * p_sim
                weighted_sim_b = r_sim_b * p_sim

                if weighted_sim_a > model_max_sim_a[model_name]:
                    model_max_sim_a[model_name] = weighted_sim_a
                    model_sim_sample_a[model_name] = (weighted_sim_a, r_sim_a, p_sim, sample)

                if weighted_sim_b > model_max_sim_b[model_name]:
                    model_max_sim_b[model_name] = weighted_sim_b
                    model_sim_sample_b[model_name] = (weighted_sim_b, r_sim_b, p_sim, sample)

            for model_name, w_sim in model_max_sim_a.items():
                score_a[model_name] += w_sim * w_resp

            for model_name, w_sim in model_max_sim_b.items():
                score_b[model_name] += w_sim * w_resp

            def append_history_similarity_evidence(evidence_list, side_label, model_sim_sample):
                ranked_items = sorted(
                    model_sim_sample.items(),
                    key=lambda item: item[1][0],
                    reverse=True,
                )
                for model_name, (weighted_sim, raw_sim, prompt_sim, _sample) in ranked_items[:max_history_evidence]:
                    evidence_list.append(
                        f"📊 {side_label} 历史综合最像 [{model_name}]：{int(weighted_sim * 100)}% "
                        f"(回复 {int(raw_sim * 100)}%，问题 {int(prompt_sim * 100)}%)"
                    )
                folded_count = len(ranked_items) - max_history_evidence
                if folded_count > 0:
                    evidence_list.append(f"📎 另有 {folded_count} 个历史候选参与计算，已折叠")

            append_history_similarity_evidence(evidence_a, "助手 A", model_sim_sample_a)
            append_history_similarity_evidence(evidence_b, "助手 B", model_sim_sample_b)
        else:
            evidence_a.append("ℹ️ 库中未找到高度相似的历史问题，采用全局指纹特征匹配模式")
            evidence_b.append("ℹ️ 库中未找到高度相似的历史问题，采用全局指纹特征匹配模式")

        def normalize_response_for_lock(text):
            return " ".join(str(text or "").split()).strip()

        def find_exact_response_lock(text):
            normalized_text = normalize_response_for_lock(text)
            if len(normalized_text) < 80:
                return ""
            for sample in dataset_copy:
                model_name = str(sample.get("model") or "").strip()
                history_text = normalize_response_for_lock(sample.get("response") or "")
                if model_name and history_text and history_text == normalized_text:
                    return model_name
            return ""

        exact_lock_a = find_exact_response_lock(response_a)
        exact_lock_b = find_exact_response_lock(response_b)
        if exact_lock_a:
            evidence_a.insert(0, f"🔒 回复与历史样本完全一致，直接锁定 [{exact_lock_a}]")
        if exact_lock_b:
            evidence_b.insert(0, f"🔒 回复与历史样本完全一致，直接锁定 [{exact_lock_b}]")

        # 3. 特征指纹匹配评分
        def calculate_fingerprint_score(text, evidence_list):
            f_scores = collections.defaultdict(float)
            text_lower = str(text or "").lower()
            
            for model_name, keywords in fingerprints_dict.items():
                match_count = 0
                matched_words = []
                for keyword in keywords:
                    kw_lower = keyword.lower()
                    if kw_lower in text_lower:
                        match_count += 1
                        matched_words.append(keyword)
                
                if match_count > 0:
                    concrete_targets = family_to_concrete_models.get(model_name, [])
                    base_score = min(1.0, match_count * 0.3)
                    
                    declaration_patterns = [
                        f"我是由{model_name}", f"我是{model_name}", 
                        f"作为{model_name}", f"基于{model_name}", 
                        f"人工智能助手{model_name}", f"我是由字节跳动" if model_name == "豆包" else "INVALID_PAT",
                        f"openai" if model_name == "ChatGPT" else "INVALID_PAT",
                        f"anthropic" if model_name == "Claude" else "INVALID_PAT",
                        f"google" if model_name == "Gemini" else "INVALID_PAT"
                    ]
                    self_claim_bonus = 0.0
                    family_terms = family_identity_terms.get(model_name, [model_name])
                    identity_hits = [
                        term for term in family_terms
                        if has_identity_context(text_lower, term)
                    ]
                    for pat in declaration_patterns:
                        if pat.lower() in text_lower:
                            identity_hits.append(pat)
                            break
                    if identity_hits:
                        self_claim_bonus = 1.65
                        evidence_list.append(
                            f"🎯 命中模型自称/来源线索: \"{identity_hits[0]}\"，强判定为 [{model_name}] 家族"
                        )

                    total_family_score = base_score + self_claim_bonus
                    if concrete_targets:
                        keyword_score = base_score / max(2, len(concrete_targets))
                        for target_model in concrete_targets:
                            f_scores[target_model] += keyword_score + self_claim_bonus
                        if self_claim_bonus > 0:
                            evidence_list.append(
                                f"🔑 [{model_name}] 家族线索已提升同族具体候选: {', '.join(concrete_targets[:3])}"
                            )
                        else:
                            evidence_list.append(
                                f"🔑 命中 [{model_name}] 家族指纹: {', '.join(matched_words)}；"
                                f"已分配给具体候选: {', '.join(concrete_targets[:3])}"
                            )
                    else:
                        f_scores[model_name] += total_family_score
                        evidence_list.append(f"🔑 命中 [{model_name}] 关键字指纹: {', '.join(matched_words)}")

            concrete_mentions = []
            for concrete_model in dataset_models:
                model_lower = concrete_model.lower()
                if len(model_lower) >= 5 and model_lower in text_lower:
                    f_scores[concrete_model] += 0.9
                    concrete_mentions.append(concrete_model)
            if concrete_mentions:
                evidence_list.append(
                    f"🏷️ 回复直接提到具体模型: {', '.join(concrete_mentions[:3])}；作为版本线索加权"
                )

            has_latex = "$$" in text_lower or "\\(" in text_lower or "\\[" in text_lower or (text_lower.count("$") >= 2)
            has_code = "```" in text_lower
            chinese_quotes = text_lower.count("“") + text_lower.count("”")
            english_quotes = text_lower.count('"')
            
            if dataset_copy:
                for model_name in dataset_models:
                    model_samples = [s for s in dataset_copy if (s.get("model") or "") == model_name]
                    if not model_samples:
                        continue
                    
                    latex_prefer = sum(1 for s in model_samples if "$$" in (s.get("response") or "") or "$" in (s.get("response") or "")) / len(model_samples) > 0.5
                    code_prefer = sum(1 for s in model_samples if "```" in (s.get("response") or "")) / len(model_samples) > 0.5
                    prefer_chinese_q = sum(1 for s in model_samples if (s.get("response") or "").count("“") > (s.get("response") or "").count('"')) / len(model_samples) > 0.5
                    
                    match_bonus = 0.0
                    if has_latex == latex_prefer and has_latex:
                        match_bonus += 0.1
                    if has_code == code_prefer and has_code:
                        match_bonus += 0.1
                    if (chinese_quotes > english_quotes) == prefer_chinese_q and chinese_quotes > 0:
                        match_bonus += 0.1
                        
                    if match_bonus > 0:
                        f_scores[model_name] += match_bonus
                        evidence_list.append(f"🎨 排版格式偏好契合 [{model_name}] (LaTeX/代码块/引号习惯)")
            
            return f_scores

        f_scores_a = calculate_fingerprint_score(response_a, evidence_a)
        f_scores_b = calculate_fingerprint_score(response_b, evidence_b)

        all_models = set(dataset_models)

        for model in all_models:
            if not model:
                continue
            if matched_samples:
                score_a[model] = score_a[model] + (f_scores_a[model] * w_finger)
                score_b[model] = score_b[model] + (f_scores_b[model] * w_finger)
            else:
                score_a[model] = f_scores_a[model]
                score_b[model] = f_scores_b[model]

        def get_probability_distribution(scores):
            family_labels = set(fingerprints_dict.keys())
            filtered_scores = {
                m: s for m, s in scores.items()
                if s > 0 and not (m in family_labels and family_to_concrete_models.get(m))
            }
            valid_scores = filtered_scores or {m: s for m, s in scores.items() if s > 0}
            if not valid_scores:
                return [{"model": "未知模型", "probability": 100}]
            
            ranked_items = sorted(valid_scores.items(), key=lambda item: item[1], reverse=True)
            visible_items = ranked_items[:3]
            if len(visible_items) == 1:
                return [{"model": visible_items[0][0], "probability": 100}]

            top_score = visible_items[0][1]
            second_score = visible_items[1][1] if len(visible_items) > 1 else 0.0
            score_reference = max(w_resp if matched_samples else 1.0, 0.01)
            top_quality = min(1.0, top_score / score_reference)
            dominance = 0.0
            if top_score > 0:
                dominance = max(0.0, min(1.0, (top_score - second_score) / top_score))

            top_probability = int(round(
                25 + (30 * top_quality) + (45 * top_quality * math.sqrt(dominance)) + (20 * dominance)
            ))
            top_probability = max(35, min(96, top_probability))

            remainder = max(0, 100 - top_probability)
            tail_items = visible_items[1:]
            tail_total = sum(score for _model, score in tail_items)
            dist = [{"model": visible_items[0][0], "probability": top_probability}]
            for index, (model_name, score) in enumerate(tail_items):
                if index == len(tail_items) - 1:
                    probability = 100 - sum(item["probability"] for item in dist)
                elif tail_total > 0:
                    probability = int(round((score / tail_total) * remainder))
                else:
                    probability = int(round(remainder / len(tail_items)))
                dist.append({"model": model_name, "probability": max(1, probability)})

            diff = 100 - sum(item["probability"] for item in dist)
            if diff != 0:
                dist[-1]["probability"] = max(1, dist[-1]["probability"] + diff)
            return dist

        dist_a = [{"model": exact_lock_a, "probability": 100}] if exact_lock_a else get_probability_distribution(score_a)
        dist_b = [{"model": exact_lock_b, "probability": 100}] if exact_lock_b else get_probability_distribution(score_b)

        def compact_evidence(items):
            if len(items) <= max_total_evidence:
                return items
            folded_count = len(items) - max_total_evidence
            return items[:max_total_evidence] + [f"📎 已折叠 {folded_count} 条低优先级证据"]

        return {
            "success": True,
            "predictions_a": dist_a[:3],
            "predictions_b": dist_b[:3],
            "evidence_a": compact_evidence(evidence_a),
            "evidence_b": compact_evidence(evidence_b)
        }

# ==========================================
# 高颜值前端 UI 代码 (HTML / CSS / JS)
# ==========================================
HTML_CONTENT = """
<!DOCTYPE html>
<html lang="zh-CN" style="background: transparent !important; background-color: rgba(0,0,0,0) !important;">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Chatbot Arena 盲猜判定仪</title>
    <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700&display=swap" rel="stylesheet">
    <style>
        :root {
            --bg-color: #0f141b;
            --panel-bg: #151c26;
            --card-bg: #18212d;
            --border-color: rgba(148, 163, 184, 0.16);
            --border-hover: rgba(47, 209, 199, 0.28);
            --text-primary: #eef2f7;
            --text-secondary: #bcc7d4;
            --text-muted: #7d8795;
            --cyan: #2fd1c7;
            --purple: #8aa0c8;
            --purple-glow: rgba(138, 160, 200, 0.12);
            --cyan-glow: rgba(47, 209, 199, 0.14);
            --success: #34d399;
            --warning: #f59e0b;
        }

        * {
            box-sizing: border-box;
            margin: 0;
            padding: 0;
            user-select: none;
        }

        body {
            background-color: var(--bg-color);
            background-image: none;
            font-family: 'Outfit', 'Segoe UI', system-ui, -apple-system, sans-serif;
            color: var(--text-primary);
            overflow: hidden;
            height: 100vh;
            display: flex;
            width: 100%;
        }

        /* 侧边栏 (展开状态时显示) */
        .sidebar {
            width: 200px;
            background: rgba(10, 15, 28, 0.8);
            border-right: 1px solid var(--border-color);
            display: flex;
            flex-direction: column;
            padding: 20px;
            backdrop-filter: blur(20px);
            z-index: 10;
        }

        .logo {
            display: flex;
            align-items: center;
            gap: 10px;
            margin-bottom: 28px;
        }

        .logo-icon {
            width: 28px;
            height: 28px;
            border-radius: 8px;
            background: linear-gradient(135deg, var(--cyan) 0%, var(--purple) 100%);
            display: flex;
            align-items: center;
            justify-content: center;
            box-shadow: 0 0 10px rgba(0, 242, 254, 0.3);
            font-weight: bold;
            color: #080c16;
            font-size: 14px;
        }

        .logo-text {
            font-weight: 700;
            font-size: 15px;
            letter-spacing: 0.5px;
            background: linear-gradient(90deg, #fff 0%, #a5b4fc 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }

        .nav-menu {
            display: flex;
            flex-direction: column;
            gap: 6px;
            flex: 1;
        }

        .nav-item {
            display: flex;
            align-items: center;
            gap: 10px;
            padding: 10px 12px;
            border-radius: 10px;
            color: var(--text-secondary);
            font-weight: 500;
            font-size: 13px;
            cursor: pointer;
            transition: all 0.3s;
        }

        .nav-item:hover {
            color: var(--text-primary);
            background: rgba(255, 255, 255, 0.02);
        }

        .nav-item.active {
            color: var(--text-primary);
            background: rgba(0, 242, 254, 0.06);
            border: 1px solid rgba(0, 242, 254, 0.12);
        }

        .nav-item svg {
            width: 16px;
            height: 16px;
            stroke: currentColor;
            fill: none;
            stroke-width: 2;
        }

        /* 主体内容 */
        .main-content {
            flex: 1;
            display: flex;
            flex-direction: column;
            overflow: hidden;
            position: relative;
        }

        /* 顶部面板 */
        .top-bar {
            height: 60px;
            border-bottom: 1px solid var(--border-color);
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 0 24px;
            background: rgba(8, 12, 22, 0.3);
            backdrop-filter: blur(10px);
            z-index: 5;
        }

        .path-display {
            font-size: 11px;
            color: var(--text-muted);
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
            max-width: 180px;
            cursor: pointer;
            border: 1px solid transparent;
            padding: 4px 8px;
            border-radius: 6px;
        }
        .path-display:hover {
            border-color: var(--border-color);
            background: rgba(255,255,255,0.02);
            color: var(--text-secondary);
        }

        .btn-top {
            background: rgba(255, 255, 255, 0.03);
            border: 1px solid var(--border-color);
            padding: 6px 12px;
            border-radius: 8px;
            color: var(--text-primary);
            font-weight: 500;
            font-size: 12px;
            cursor: pointer;
            display: flex;
            align-items: center;
            gap: 6px;
            transition: all 0.3s;
        }

        .btn-top:hover {
            border-color: var(--cyan);
            background: rgba(0, 242, 254, 0.05);
        }

        /* 视图窗口 */
        .view-pane {
            flex: 1;
            padding: 20px;
            overflow-y: auto;
            display: none;
            position: relative;
        }

        .view-pane.active {
            display: block;
        }

        .glass-panel {
            background: var(--panel-bg);
            border: 1px solid var(--border-color);
            border-radius: 12px;
            padding: 16px;
            backdrop-filter: blur(15px);
            margin-bottom: 16px;
        }

        /* === 紧凑模式的控制器与看板设计 === */
        .live-controls-row {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 16px;
            background: rgba(10, 15, 28, 0.4);
            padding: 10px;
            border-radius: 10px;
            border: 1px solid rgba(255,255,255,0.02);
        }

        .toggle-group {
            display: flex;
            align-items: center;
            gap: 8px;
        }

        /* 高科技滑块开关 */
        .switch {
            position: relative;
            display: inline-block;
            width: 36px;
            height: 20px;
        }
        .switch input { 
            opacity: 0;
            width: 0;
            height: 0;
        }
        .slider {
            position: absolute;
            cursor: pointer;
            top: 0; left: 0; right: 0; bottom: 0;
            background-color: rgba(255,255,255,0.06);
            transition: .3s;
            border-radius: 10px;
            border: 1px solid var(--border-color);
        }
        .slider:before {
            position: absolute;
            content: "";
            height: 12px;
            width: 12px;
            left: 3px;
            bottom: 3px;
            background-color: var(--text-secondary);
            transition: .3s;
            border-radius: 50%;
        }
        input:checked + .slider {
            background-color: rgba(0, 242, 254, 0.15);
            border-color: rgba(0, 242, 254, 0.4);
        }
        input:checked + .slider:before {
            transform: translateX(16px);
            background-color: var(--cyan);
            box-shadow: 0 0 8px var(--cyan);
        }

        .toggle-label {
            font-size: 11px;
            font-weight: 600;
            color: var(--text-secondary);
        }

        /* 自动监听端口设置 */
        .port-input-wrapper {
            display: flex;
            align-items: center;
            gap: 4px;
            font-size: 11px;
            color: var(--text-muted);
        }
        .port-input {
            width: 48px;
            background: rgba(0,0,0,0.3);
            border: 1px solid var(--border-color);
            border-radius: 4px;
            padding: 2px 4px;
            color: var(--cyan);
            font-family: inherit;
            font-size: 11px;
            outline: none;
            text-align: center;
            user-select: text;
        }

        /* 看板栅格 */
        .board-grid {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 16px;
        }

        .board-column {
            background: rgba(22, 33, 59, 0.25);
            border: 1px solid rgba(255,255,255,0.03);
            border-radius: 12px;
            padding: 14px;
            position: relative;
            overflow: hidden;
        }

        .board-col-title {
            font-size: 13px;
            font-weight: 700;
            margin-bottom: 12px;
            display: flex;
            align-items: center;
            justify-content: space-between;
        }
        .col-title-a { color: var(--cyan); }
        .col-title-b { color: var(--purple); }

        .board-col-title span {
            font-size: 9px;
            padding: 2px 6px;
            border-radius: 4px;
            font-weight: 700;
            background: rgba(255,255,255,0.04);
            color: var(--text-muted);
        }

        /* 呼吸红灯闪烁 */
        @keyframes pulse-red {
            0% { box-shadow: 0 0 0 0 rgba(239, 68, 68, 0.4); background: #ef4444; }
            70% { box-shadow: 0 0 0 6px rgba(239, 68, 68, 0); background: #ef4444; }
            100% { box-shadow: 0 0 0 0 rgba(239, 68, 68, 0); background: #ef4444; }
        }
        .dot-active {
            animation: pulse-red 2s infinite;
        }

        .monitor-banner {
            font-size: 11px;
            padding: 8px 12px;
            border-radius: 8px;
            background: rgba(255,255,255,0.02);
            border: 1px solid var(--border-color);
            margin-bottom: 16px;
            display: flex;
            align-items: center;
            gap: 8px;
            color: var(--text-secondary);
            user-select: text;
        }

        .status-dot {
            width: 7px;
            height: 7px;
            border-radius: 50%;
            background: #64748b;
        }

        .btn-launch-debug {
            display: none;
            align-items: center;
            justify-content: center;
            width: auto;
            padding: 5px 10px;
            border-radius: 6px;
            background: linear-gradient(135deg, #00f2fe 0%, #4facfe 100%);
            color: #0d1527;
            font-weight: 600;
            font-size: 11px;
            border: none;
            cursor: pointer;
            box-shadow: 0 4px 10px rgba(0, 242, 254, 0.2);
            transition: all 0.3s ease;
            margin-top: 4px;
            margin-bottom: 2px;
        }
        .btn-launch-debug:hover {
            transform: translateY(-1px);
            box-shadow: 0 6px 15px rgba(0, 242, 254, 0.4);
            filter: brightness(1.1);
        }
        .btn-launch-debug:active {
            transform: translateY(0);
        }

        /* 备用手动区与预览区 (可折叠) */
        .collapsible-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            font-size: 12px;
            color: var(--text-muted);
            cursor: pointer;
            padding: 8px 0;
            border-top: 1px solid var(--border-color);
            margin-top: 12px;
        }
        .collapsible-header:hover {
            color: var(--text-secondary);
        }

        .collapsible-body {
            display: none;
            padding-top: 12px;
        }

        /* 各种按钮与表单同compact适配 */
        .input-group {
            display: flex;
            flex-direction: column;
            gap: 6px;
            margin-bottom: 12px;
            position: relative;
        }
        .input-group label {
            font-size: 11px;
            color: var(--text-secondary);
        }
        .input-text, .input-textarea {
            width: 100%;
            background: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 8px;
            color: var(--text-primary);
            font-family: inherit;
            font-size: 13px;
            outline: none;
            user-select: text;
        }
        .input-text { padding: 8px 12px; }
        .input-textarea { padding: 10px; height: 100px; resize: none; line-height: 1.4; }

        .btn-predict {
            background: linear-gradient(135deg, var(--cyan) 0%, #0077ff 100%);
            border: none;
            border-radius: 10px;
            color: #080c16;
            font-weight: 700;
            font-size: 13px;
            padding: 10px 24px;
            cursor: pointer;
            width: 100%;
            box-shadow: 0 0 10px rgba(0, 242, 254, 0.2);
            transition: all 0.3s;
        }
        .btn-predict:hover {
            transform: translateY(-1px);
            box-shadow: 0 0 15px rgba(0, 242, 254, 0.4);
        }

        .results-mini-card {
            border: 1px solid var(--border-color);
            border-radius: 10px;
            padding: 12px;
            margin-bottom: 12px;
            position: relative;
            background: rgba(15, 23, 42, 0.4);
        }

        .prob-bar-container {
            margin-bottom: 10px;
        }
        .prob-labels {
            display: flex;
            justify-content: space-between;
            font-size: 12px;
            margin-bottom: 4px;
        }
        .prob-name { font-weight: 500; }
        .prob-val { font-weight: 700; color: var(--cyan); }
        .prob-bg {
            height: 6px;
            background: rgba(255,255,255,0.03);
            border-radius: 3px;
            overflow: hidden;
        }
        .prob-fill {
            height: 100%;
            border-radius: 3px;
            width: 0%;
            transition: width 1s;
        }
        .prob-fill-cyan { background: linear-gradient(90deg, #00d2ff, var(--cyan)); }
        .prob-fill-purple { background: linear-gradient(90deg, #9d4edd, var(--purple)); }

        .evidence-list-mini {
            list-style: none;
            font-size: 11px;
            color: var(--text-muted);
            display: flex;
            flex-direction: column;
            gap: 4px;
            border-top: 1px solid rgba(255,255,255,0.03);
            padding-top: 8px;
            margin-top: 8px;
        }
        .evidence-item-mini {
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
            padding: 2px 4px;
            background: rgba(255,255,255,0.01);
            border-radius: 4px;
        }
        .evidence-item-mini.highlight {
            color: var(--text-secondary);
        }

        /* === 宽面板与数据集布局 === */
        .table-toolbar {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 16px;
            gap: 12px;
        }
        .search-wrapper {
            position: relative;
            flex: 1;
            max-width: 300px;
        }
        .search-input {
            width: 100%;
            background: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 8px 12px 8px 32px;
            color: var(--text-primary);
            outline: none;
            font-size: 12px;
            user-select: text;
        }
        .search-wrapper svg {
            position: absolute; left: 10px; top: 50%;
            transform: translateY(-50%);
            width: 14px; height: 14px;
            stroke: var(--text-muted); fill: none; stroke-width: 2;
        }
        .table-container {
            border-radius: 8px;
            overflow: hidden;
            border: 1px solid var(--border-color);
            max-height: 480px;
            overflow-y: auto;
        }
        .dataset-table {
            width: 100%;
            border-collapse: collapse;
            text-align: left;
            font-size: 12px;
        }
        .dataset-table th {
            background: rgba(10, 15, 28, 0.6);
            color: var(--text-secondary);
            font-weight: 600;
            padding: 12px;
            border-bottom: 1px solid var(--border-color);
            position: sticky; top: 0;
            z-index: 1;
        }
        .dataset-table td {
            padding: 12px;
            border-bottom: 1px solid var(--border-color);
            color: var(--text-primary);
        }
        .table-prompt-cell {
            max-width: 200px;
            white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
            user-select: text;
        }
        .table-model-badge {
            background: rgba(0, 242, 254, 0.08);
            color: var(--cyan);
            border: 1px solid rgba(0, 242, 254, 0.12);
            padding: 2px 6px;
            border-radius: 4px;
            font-size: 11px;
            font-weight: 600;
        }
        .tag-badge {
            background: rgba(255,255,255,0.03);
            border: 1px solid rgba(255,255,255,0.05);
            color: var(--text-secondary);
            padding: 1px 4px;
            border-radius: 3px;
            font-size: 9px;
        }
        .actions-cell {
            display: flex; gap: 8px;
        }

        /* 侧边滑出抽屉 */
        .drawer-overlay {
            position: fixed; top: 0; right: 0; width: 100vw; height: 100vh;
            background: rgba(0,0,0,0.5); backdrop-filter: blur(4px); z-index: 100;
            display: none; opacity: 0; transition: opacity 0.3s;
        }
        .drawer-overlay.active { display: block; opacity: 1; }
        .drawer {
            position: fixed; top: 0; right: -420px; width: 420px; height: 100vh;
            background: #0d1323; border-left: 1px solid var(--border-color);
            box-shadow: -10px 0 30px rgba(0,0,0,0.5); z-index: 101; padding: 24px;
            display: flex; flex-direction: column; transition: right 0.3s;
        }
        .drawer.active { right: 0; }
        .drawer-body { flex: 1; overflow-y: auto; }

        /* 配置指纹列表 */
        .fingerprints-list {
            display: flex; flex-direction: column; gap: 8px;
            max-height: 280px; overflow-y: auto;
        }
        .fingerprint-edit-item {
            display: grid; grid-template-columns: 80px 1fr;
            align-items: center; gap: 8px;
            background: rgba(255,255,255,0.01); padding: 6px 10px;
            border-radius: 6px; border: 1px solid var(--border-color);
        }
        .fp-name { font-weight: 600; font-size: 12px; }
        .fp-input {
            background: rgba(0,0,0,0.2); border: 1px solid var(--border-color);
            padding: 4px 8px; border-radius: 4px; color: var(--text-primary);
            font-size: 11px; outline: none; user-select: text;
        }

        .toast {
            position: fixed; bottom: 20px; right: 20px;
            background: rgba(15, 23, 42, 0.9); border: 1px solid var(--border-color);
            border-radius: 10px; padding: 10px 20px; color: var(--text-primary);
            box-shadow: 0 10px 20px rgba(0,0,0,0.4); display: flex;
            align-items: center; gap: 8px; z-index: 1000;
            transform: translateY(100px); opacity: 0; transition: all 0.3s;
            font-size: 12px;
        }
        .toast.active { transform: translateY(0); opacity: 1; }

        /* ==========================================
           🚀 托盘与多模式窗口样式 (Layered Styles)
           ========================================== */

        html, body {
            background: transparent !important;
        }

        /* 统一的页面背景 */
        .app-window-view {
            background-color: transparent;
            background-image: 
                radial-gradient(circle at 10% 20%, rgba(0, 242, 254, 0.04) 0%, transparent 45%),
                radial-gradient(circle at 90% 80%, rgba(199, 125, 255, 0.05) 0%, transparent 45%);
            border: 1px solid rgba(255, 255, 255, 0.08);
            border-radius: 16px;
            box-shadow: 0 20px 50px rgba(0, 0, 0, 0.6);
            overflow: hidden;
            display: none;
            width: 100vw;
            height: 100vh;
            flex-direction: row;
        }

        /* 模式控制开关 */
        body.mode-compact .app-window-view { display: flex; }
        body.mode-expanded .app-window-view { display: flex; }

        /* 窗口无边框拖拽适配 */
        .top-bar {
            -webkit-app-region: drag;
        }
        .top-bar * {
            -webkit-app-region: no-drag;
        }

        /* 顶部右侧控制器 */
        .win-controls {
            display: flex;
            align-items: center;
            gap: 8px;
            -webkit-app-region: no-drag;
        }

        .win-btn {
            width: 22px;
            height: 22px;
            border-radius: 50%;
            background: rgba(255, 255, 255, 0.04);
            border: 1px solid var(--border-color);
            color: var(--text-secondary);
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 9px;
            cursor: pointer;
            transition: all 0.3s;
        }

        .win-btn:hover {
            background: rgba(255, 255, 255, 0.1);
            color: var(--text-primary);
        }

        .win-btn-close:hover {
            background: #ef4444 !important;
            border-color: #ef4444;
            color: #fff !important;
        }

        .win-btn-shrink:hover {
            background: var(--cyan) !important;
            border-color: var(--cyan);
            color: #080c16 !important;
        }

        /* 高颜值欢迎卡片重写 */
        .empty-workspace-overlay {
            position: absolute;
            top: 0; left: 0; width: 100%; height: 100%;
            background: rgba(8, 12, 22, 0.95);
            backdrop-filter: blur(25px);
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            z-index: 90;
            padding: 30px;
        }

        .empty-card {
            background: rgba(8, 12, 22, 0.90);
            border: 1px solid rgba(0, 242, 254, 0.12);
            border-radius: 12px;
            padding: 35px 25px;
            max-width: 330px;
            box-shadow: 0 15px 35px rgba(0,0,0,0.5), inset 0 0 15px rgba(0, 242, 254, 0.05);
            display: flex;
            flex-direction: column;
            align-items: center;
            backdrop-filter: blur(10px);
        }

        .empty-icon-glow {
            position: relative;
            width: 55px;
            height: 55px;
            border-radius: 50%;
            background: rgba(0, 242, 254, 0.08);
            border: 1px solid rgba(0, 242, 254, 0.25);
            display: flex;
            align-items: center;
            justify-content: center;
            margin-bottom: 18px;
            box-shadow: 0 0 15px rgba(0, 242, 254, 0.15);
        }

        .empty-icon-glow svg {
            width: 22px;
            height: 22px;
            stroke: var(--cyan);
            fill: none;
            stroke-width: 2;
        }

        .empty-title-new {
            font-size: 14.5px;
            font-weight: 700;
            margin-bottom: 10px;
            background: linear-gradient(90deg, #fff 0%, #a5b4fc 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            text-align: center;
        }

        .empty-desc-new {
            font-size: 11px;
            color: var(--text-secondary);
            line-height: 1.6;
            margin-bottom: 24px;
            text-align: center;
        }

        .btn-primary-glow {
            background: linear-gradient(135deg, var(--cyan) 0%, #0077ff 100%);
            border: none;
            border-radius: 10px;
            color: #080c16;
            font-weight: 700;
            font-size: 12px;
            padding: 10px 24px;
            cursor: pointer;
            box-shadow: 0 0 15px rgba(0, 242, 254, 0.25);
            transition: all 0.3s;
        }

        .btn-primary-glow:hover {
            transform: translateY(-1px);
            box-shadow: 0 0 25px rgba(0, 242, 254, 0.5);
        }

        /* 最终主题覆盖：展开/紧凑面板必须是完整深色界面，避免透明窗口露出白底或桌面。 */
        body.mode-compact,
        body.mode-expanded {
            background: var(--bg-color) !important;
            background-color: var(--bg-color) !important;
            background-image: none !important;
        }

        body.mode-compact .app-window-view,
        body.mode-expanded .app-window-view {
            background: #0f141b !important;
            background-image: none !important;
            border: 1px solid rgba(148, 163, 184, 0.2);
            border-radius: 10px;
            box-shadow: 0 18px 42px rgba(0, 0, 0, 0.45);
        }

        .sidebar {
            background: #151c26 !important;
            border-right: 1px solid var(--border-color);
            backdrop-filter: none !important;
        }

        .main-content {
            background: linear-gradient(180deg, #111720 0%, #0f141b 100%) !important;
        }

        .top-bar {
            background: #131a24 !important;
            backdrop-filter: none !important;
        }

        .logo-text,
        .empty-title-new {
            color: #eef2f7 !important;
            background: none !important;
            -webkit-text-fill-color: currentColor !important;
            letter-spacing: 0 !important;
        }

        .logo-icon,
        .btn-predict,
        .btn-primary-glow,
        .btn-launch-debug {
            background: linear-gradient(135deg, #2fd1c7 0%, #4f7cff 100%) !important;
            color: #081018 !important;
            box-shadow: 0 8px 20px rgba(47, 209, 199, 0.16) !important;
        }

        .nav-item {
            border-radius: 8px !important;
        }

        .nav-item:hover {
            background: rgba(255, 255, 255, 0.04) !important;
        }

        .nav-item.active {
            background: rgba(47, 209, 199, 0.08) !important;
            border: 1px solid rgba(47, 209, 199, 0.16) !important;
        }

        .glass-panel,
        .live-controls-row,
        .board-column,
        .monitor-banner,
        .results-mini-card,
        .empty-card,
        .drawer,
        .toast {
            background: #151c26 !important;
            border-color: var(--border-color) !important;
            backdrop-filter: none !important;
        }

        .input-text,
        .input-textarea,
        .search-input,
        .port-input,
        .fp-input {
            background: #18212d !important;
            border-color: var(--border-color) !important;
        }

        .table-container {
            background: #151c26 !important;
            border-color: var(--border-color) !important;
        }

        .dataset-table th {
            background: #111820 !important;
        }

        .dataset-table tr:hover td {
            background: rgba(47, 209, 199, 0.04) !important;
        }

        .empty-workspace-overlay {
            background: rgba(10, 14, 20, 0.96) !important;
            backdrop-filter: none !important;
        }
    </style>
</head>
<body class="mode-compact">

    <!-- 主面板视口 (包括侧边栏和主工作区) -->
    <div class="app-window-view" id="app-window" style="display:flex;">

    <!-- 初始未选目录遮罩 -->
        <div id="empty-workspace" class="empty-workspace-overlay">
            <div class="empty-card">
                <div class="empty-icon-glow">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>
                </div>
                <div class="empty-title-new">Arena 盲猜判定仪</div>
                <div class="empty-desc-new">请先关联或新建一个本地文件夹，作为您的盲猜数据采样工作区。</div>
                <button class="btn-primary-glow" onclick="selectWorkspace()">📂 关联采样工作区</button>
            </div>
        </div>

    <!-- 侧边栏 (默认compact隐藏，在expanded才显示) -->
    <div class="sidebar" id="app-sidebar" style="display:none;">
        <div class="logo">
            <div class="logo-icon">A</div>
            <div class="logo-text">Arena Detector</div>
        </div>
        <div class="nav-menu">
            <div class="nav-item active" id="nav-btn-predictor" onclick="clickSidebarTab('tab-predictor', this)">
                <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><path d="m4.93 4.93 4.24 4.24M14.83 9.17l4.24-4.24M14.83 14.83l4.24 4.24M9.17 14.83l-4.24 4.24"/></svg>
                <span>盲猜判定仪</span>
            </div>
            <div class="nav-item" onclick="clickSidebarTab('tab-dataset', this)">
                <svg viewBox="0 0 24 24"><path d="M12 2v20M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/></svg>
                <span>历史采样库</span>
            </div>
            <div class="nav-item" onclick="clickSidebarTab('tab-settings', this)">
                <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>
                <span>配置与指纹</span>
            </div>
        </div>
    </div>

    <!-- 主体区域 -->
    <div class="main-content">
        <!-- 统一 Header -->
        <div class="top-bar pywebview-drag-region" id="top-drag-bar">
            <div class="path-display" id="top-workspace-path" onclick="selectWorkspace()" title="点击更改采样库工作目录">
                未载入工作区
            </div>
            
            <div style="display:flex; align-items:center; gap:12px;">
                <button class="btn-top" id="btn-resize" onclick="toggleWindowMode()">
                    <span>⚙️ 展开管理面板</span>
                </button>
                <div class="win-controls" style="-webkit-app-region: no-drag;">
                    <button class="win-btn win-btn-minimize" onclick="window.pywebview.api.minimize_window()" title="最小化">🕳</button>
                    <button class="win-btn win-btn-shrink" onclick="hideToTray()" title="隐藏到系统托盘">↘</button>
                    <button class="win-btn win-btn-close" onclick="window.pywebview.api.close_app()" title="关闭程序">❌</button>
                </div>
            </div>
        </div>

        <!-- ================= Tab 1: 盲猜判定仪 ================= -->
        <div id="tab-predictor" class="view-pane active">
            
            <!-- Arena 事件监听控制区 -->
            <div class="live-controls-row">
                <div class="toggle-group">
                    <label class="switch">
                        <input type="checkbox" id="toggle-monitor" onchange="handleMonitorToggle(this)" checked>
                        <span class="slider"></span>
                    </label>
                    <span class="toggle-label" title="开启后从新测试版服务层事件文件接收 Arena 问答">📡 监听新测试版 Arena 事件</span>
                </div>
                
                <div class="port-input-wrapper">
                    事件源:<span class="port-input" style="display:inline-flex; align-items:center; justify-content:center; min-width:112px;">JSONL</span>
                    <input type="hidden" id="cfg-port" value="9222">
                </div>

                <div class="toggle-group">
                    <label class="switch">
                        <input type="checkbox" id="toggle-collect" checked>
                        <span class="slider"></span>
                    </label>
                    <span class="toggle-label" title="事件中包含真实模型名时自动保存到采样库；当前回答监听不依赖浏览器翻牌">📥 翻牌自动采样</span>
                </div>
            </div>

            <!-- 事件连接状态横幅 -->
            <div id="monitor-banner" class="monitor-banner" style="flex-direction: column; align-items: flex-start; gap: 6px;">
                <div style="display: flex; align-items: center; gap: 8px; width: 100%;">
                    <span id="monitor-status-dot" class="status-dot"></span>
                    <span id="monitor-status-text" style="flex: 1;">Arena 事件监听未开启</span>
                </div>
                <button id="btn-launch-debug" class="btn-launch-debug" style="display: none;" onclick="launchAndConnectChrome(event)">🚀 一键隔离启动调试版 Chrome</button>
            </div>

            <!-- 盲猜预测看板 -->
            <div class="board-grid" id="mini-results-board" style="margin-bottom:16px; display:none;">
                <!-- 助手 A 看板 -->
                <div class="board-column" id="mini-card-a">
                    <div class="board-col-title col-title-a">
                        <h3>助手 A 判定</h3>
                        <span>Assistant A</span>
                    </div>
                    <div id="mini-prob-container-a"></div>
                    <ul class="evidence-list-mini" id="mini-evidence-list-a"></ul>
                </div>

                <!-- 助手 B 看板 -->
                <div class="board-column" id="mini-card-b">
                    <div class="board-col-title col-title-b">
                        <h3>助手 B 判定</h3>
                        <span>Assistant B</span>
                    </div>
                    <div id="mini-prob-container-b"></div>
                    <ul class="evidence-list-mini" id="mini-evidence-list-b"></ul>
                </div>
            </div>

            <!-- 折叠式的 Prompt/Response 手动区与预览区 (可折叠) -->
            <div class="glass-panel" style="margin-bottom: 0;">
                <div class="collapsible-header" onclick="toggleCollapsibleManual()">
                    <span id="collapsible-toggle-icon">▶</span>
                    <span>手动比对与数据预览 (可折叠)</span>
                </div>
                
                <div class="collapsible-body" id="collapsible-manual-body">
                    <div class="input-group">
                        <label for="predictor-prompt">输入测试问题 (Prompt)</label>
                        <input type="text" id="predictor-prompt" class="input-text" placeholder="输入当前测试问题，系统会自动模糊匹配历史记录..." oninput="handlePromptInput(this)" onblur="hideAutocomplete()" autocomplete="off">
                        <div id="autocomplete-box" class="autocomplete-list"></div>
                    </div>

                    <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px;">
                        <div class="input-group">
                            <div class="textarea-header">
                                <label for="response-a">助手 A 的回复</label>
                                <button class="btn-paste" onclick="pasteText('response-a')">📋 粘贴</button>
                            </div>
                            <textarea id="response-a" class="input-textarea" placeholder="在此粘贴助手 A 的回复..."></textarea>
                        </div>
                        <div class="input-group">
                            <div class="textarea-header">
                                <label for="response-b">助手 B 的回复</label>
                                <button class="btn-paste" onclick="pasteText('response-b')">📋 粘贴</button>
                            </div>
                            <textarea id="response-b" class="input-textarea" placeholder="在此粘贴助手 B 的回复..."></textarea>
                        </div>
                    </div>

                    <div style="margin-top:12px;">
                        <button class="btn-predict" onclick="runPrediction()">智能判定双边模型</button>
                    </div>
                </div>
            </div>
        </div>

        <!-- ================= Tab 2: 历史采样库 ================= -->
        <div id="tab-dataset" class="view-pane">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:16px;">
                <h2>📦 历史问答采样库</h2>
                <div style="display:flex; align-items:center; gap:8px;">
                    <button class="btn-top" onclick="importSamples()">导入</button>
                    <button class="btn-top" onclick="exportSamples()">导出</button>
                    <button class="btn-top" onclick="showAddSampleDrawer()">➕ 新增采样数据</button>
                </div>
            </div>

            <div class="glass-panel">
                <div class="table-toolbar">
                    <div class="search-wrapper">
                        <svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></svg>
                        <input type="text" id="dataset-search" class="search-input" placeholder="搜索问题、模型、标签..." oninput="renderTable()">
                    </div>
                    <div style="font-size:11px; color:var(--text-muted);" id="dataset-count">已加载 0 个采样</div>
                </div>

                <div class="table-container">
                    <table class="dataset-table">
                        <thead>
                            <tr>
                                <th>测试问题 (Prompt)</th>
                                <th>模型归属</th>
                                <th>回复摘要</th>
                                <th>特征标签</th>
                                <th style="width:80px;">操作</th>
                            </tr>
                        </thead>
                        <tbody id="dataset-table-body"></tbody>
                    </table>
                </div>
            </div>
        </div>

        <!-- ================= Tab 3: 配置与指纹 ================= -->
        <div id="tab-settings" class="view-pane">
            <h2>⚙ 配置中心 & 模型指纹库</h2>
            
            <div style="display:grid; grid-template-columns: 1.2fr 1fr; gap:20px;">
                <div class="glass-panel">
                    <div style="font-weight:600; font-size:14px; margin-bottom:16px;">算法权重配置</div>
                    
                    <div class="setting-row">
                        <div class="setting-header">
                            <span class="setting-label">问题匹配相似度阈值</span>
                            <span class="setting-val-display" id="val-sim-threshold">60%</span>
                        </div>
                        <input type="range" id="cfg-sim-threshold" class="setting-slider" min="30" max="95" value="60" oninput="updateSliderVal('sim-threshold', this.value)">
                    </div>

                    <div class="setting-row">
                        <div class="setting-header">
                            <span class="setting-label">相似历史回复比重</span>
                            <span class="setting-val-display" id="val-w-resp">50%</span>
                        </div>
                        <input type="range" id="cfg-w-resp" class="setting-slider" min="10" max="80" value="50" oninput="updateSliderVal('w-resp', this.value)">
                    </div>

                    <div class="setting-row">
                        <div class="setting-header">
                            <span class="setting-label">特征指纹匹配比重</span>
                            <span class="setting-val-display" id="val-w-finger">20%</span>
                        </div>
                        <input type="range" id="cfg-w-finger" class="setting-slider" min="10" max="60" value="20" oninput="updateSliderVal('w-finger', this.value)">
                    </div>
                </div>

                <div class="glass-panel">
                    <div style="font-weight:600; font-size:14px; margin-bottom:12px;">模型口癖指纹定义</div>
                    <div class="fingerprints-list" id="fingerprints-list-box"></div>
                    <div style="margin-top:12px; display:flex; justify-content:flex-end;">
                        <button class="btn-top" onclick="saveFingerprints()">💾 保存指纹配置</button>
                    </div>
                </div>
            </div>
        </div>
    </div>

    <!-- 采样编辑侧边弹窗抽屉 -->
    <div class="drawer-overlay" id="drawer-overlay" onclick="closeDrawer()"></div>
    <div class="drawer" id="drawer">
        <div class="drawer-body">
            <h3 style="margin-bottom:16px;" id="drawer-title">新增采样记录</h3>
            <input type="hidden" id="form-id">
            <div class="input-group">
                <label for="form-prompt">问题 (Prompt)</label>
                <input type="text" id="form-prompt" class="input-text">
            </div>
            <div class="input-group">
                <label for="form-model">归属模型</label>
                <input type="text" id="form-model" class="input-text" placeholder="如：ChatGPT">
            </div>
            <div class="input-group">
                <label for="form-response">回复内容</label>
                <textarea id="form-response" class="input-textarea" style="height:140px;"></textarea>
            </div>
            <div class="input-group">
                <label for="form-tags">标签 (英文逗号分隔)</label>
                <input type="text" id="form-tags" class="input-text" placeholder="标签">
            </div>
        </div>
        <div style="display:flex; justify-content:flex-end; gap:8px; margin-top:16px;">
            <button class="btn-top" style="background:none;" onclick="closeDrawer()">取消</button>
            <button class="btn-predict" style="width:auto;" onclick="submitSampleForm()">保存</button>
        </div>
    </div>

    <div class="toast" id="toast-notify">
        <span id="toast-icon" class="toast-icon"></span>
        <span id="toast-message">提示内容</span>
    </div>

    <script>
        let currentWorkspace = "";
        let dataset = [];
        let config = { simThreshold: 60, wResp: 50, wFinger: 20 };
        let fingerprints = {
            "豆包": ["字节跳动", "豆包", "doubao", "bytedance", "coze"],
            "ChatGPT": ["openai", "chatgpt", "gpt-4o", "gpt-4", "gpt-3.5", "gpt-4o-mini", "chatgpt-4o"],
            "Claude": ["anthropic", "claude-3-5", "claude-3", "sonnet", "haiku", "opus", "claude 3.5"],
            "Gemini": ["google", "gemini", "谷歌", "gemini-1.5", "gemini-pro", "gemini-flash"],
            "Kimi": ["moonshot", "月之暗面", "kimi", "kimi.ai"],
            "DeepSeek": ["deepseek", "深度求索", "deepseek-coder", "deepseek-chat"],
            "文心一言": ["百度", "文心", "ernie", "yiyan"],
            "通义千问": ["阿里", "通义", "千问", "qwen"],
            "腾讯元宝": ["腾讯", "混元", "hunyuan", "元宝"]
        };
        
        let windowMode = 'compact';
        let isMonitorActive = false;
        let isCollapsibleManualOpen = false;
        let defaultMonitorStarted = false;

        window.addEventListener('pywebviewready', () => {
            setWindowModeFromNative('compact');

            document.getElementById('toggle-monitor').checked = true;
            document.getElementById('toggle-collect').checked = true;

            window.pywebview.api.get_last_workspace().then(lastWorkspace => {
                if (lastWorkspace) {
                    currentWorkspace = lastWorkspace;
                    document.getElementById('empty-workspace').style.display = 'none';
                    return loadWorkspaceData(currentWorkspace);
                }
                return null;
            }).catch(err => {
                console.error("Error loading last workspace:", err);
            }).finally(() => {
                startDefaultArenaMonitor();
            });
            
            document.getElementById('toggle-collect').addEventListener('change', function() {
                window.pywebview.api.update_auto_collect(this.checked).catch(err => console.error(err));
                if (this.checked) {
                    showToast('📥 自动身份翻牌采样已开启！');
                } else {
                    showToast('ℹ 自动采样已关闭');
                }
            });
        });

        // ==========================================
        // 🧭 窗口与托盘模式切换核心逻辑
        // ==========================================

        function setWindowModeFromNative(mode) {
            const nextMode = mode === 'expanded' ? 'expanded' : 'compact';
            const btn = document.getElementById('btn-resize');
            const sidebar = document.getElementById('app-sidebar');

            windowMode = nextMode;
            document.body.className = 'mode-' + nextMode;
            document.getElementById('app-window').style.display = 'flex';

            if (nextMode === 'expanded') {
                sidebar.style.display = 'flex';
                btn.querySelector('span').innerText = '紧凑小窗';
            } else {
                sidebar.style.display = 'none';
                clickSidebarTab('tab-predictor', document.getElementById('nav-btn-predictor'));
                btn.querySelector('span').innerText = '⚙️ 展开管理面板';
            }
        }

        function hideToTray() {
            windowMode = 'tray';
            window.pywebview.api.hide_to_tray().catch(err => {
                windowMode = 'compact';
                showToast('隐藏到系统托盘失败: ' + err, 'error');
            });
        }

        function showCompactWindow(e) {
            if (e) {
                e.stopPropagation();
            }
            window.pywebview.api.show_window('compact').then(() => {
                setWindowModeFromNative('compact');
            }).catch(err => showToast('打开判定小窗失败: ' + err, 'error'));
        }

        function toggleWindowMode() {
            const btn = document.getElementById('btn-resize');
            const sidebar = document.getElementById('app-sidebar');
            
            if (windowMode === 'compact') {
                windowMode = 'expanded';
                window.pywebview.api.resize_window('expanded').then(() => {
                    document.body.className = 'mode-expanded';
                    document.getElementById('app-window').style.display = 'flex';
                    sidebar.style.display = 'flex';
                    btn.querySelector('span').innerText = '紧凑小窗';
                }).catch(err => {
                    showToast('窗口缩放失败: ' + err, 'error');
                });
            } else {
                windowMode = 'compact';
                sidebar.style.display = 'none';
                clickSidebarTab('tab-predictor', document.getElementById('nav-btn-predictor'));
                window.pywebview.api.resize_window('compact').then(() => {
                    document.body.className = 'mode-compact';
                    document.getElementById('app-window').style.display = 'flex';
                    btn.querySelector('span').innerText = '⚙️ 展开管理面板';
                }).catch(err => {
                    showToast('窗口缩放失败: ' + err, 'error');
                });
            }
        }

        // ==========================================
        // 📡 自动网络流拦截与翻牌采样回调部分
        // ==========================================

        function startDefaultArenaMonitor() {
            if (defaultMonitorStarted) {
                return;
            }
            defaultMonitorStarted = true;
            const port = parseInt(document.getElementById('cfg-port').value.trim()) || 9222;
            const monitorToggle = document.getElementById('toggle-monitor');
            const collectToggle = document.getElementById('toggle-collect');
            monitorToggle.checked = true;
            collectToggle.checked = true;

            window.pywebview.api.update_auto_collect(true).catch(err => console.error(err));
            window.pywebview.api.start_auto_monitor(port, true).catch(err => {
                monitorToggle.checked = false;
                showToast('❌ 默认启动事件监听异常: ' + err, 'error');
            });
        }

        function handleMonitorToggle(checkbox) {
            const port = parseInt(document.getElementById('cfg-port').value.trim()) || 9222;
            const autoCollect = document.getElementById('toggle-collect').checked;

            if (checkbox.checked) {
                window.pywebview.api.start_auto_monitor(port, autoCollect).catch(err => {
                    showToast('❌ 启动自动监听异常: ' + err, 'error');
                });
            } else {
                window.pywebview.api.stop_auto_monitor().catch(err => {
                    showToast('❌ 关闭自动监听异常: ' + err, 'error');
                });
            }
        }

        function onReceiveMonitorStatus(isActive, message) {
            isMonitorActive = !!isActive;
            document.getElementById('toggle-monitor').checked = isMonitorActive;

            const dot = document.getElementById('monitor-status-dot');
            const text = document.getElementById('monitor-status-text');
            
            text.innerText = message;
            if (isMonitorActive) {
                dot.className = 'status-dot dot-active';
                dot.style.background = '#ef4444';
            } else {
                dot.className = 'status-dot';
                dot.style.background = '#64748b';
            }

            // 当无法连接时，显示一键隔离启动调试版 Chrome 按钮
            const launchBtn = document.getElementById('btn-launch-debug');
            if (!isMonitorActive && message && (message.includes('无法连接') || message.includes('未检测到调试端口'))) {
                launchBtn.style.display = 'inline-flex';
            } else {
                launchBtn.style.display = 'none';
            }
        }

        function launchAndConnectChrome(e) {
            if (e) e.stopPropagation();
            const port = parseInt(document.getElementById('cfg-port').value.trim()) || 9222;
            const autoCollect = document.getElementById('toggle-collect').checked;
            
            showToast('🚀 正在尝试多开启动调试版 Chrome...');
            
            window.pywebview.api.launch_debug_chrome(port).then(res => {
                if (res.success) {
                    showToast('✅ 调试版 Chrome 已启动，尝试在 1.5 秒后建立网络连接...', 'success');
                    setTimeout(() => {
                        window.pywebview.api.start_auto_monitor(port, autoCollect).catch(err => {
                            showToast('❌ 自动网络监测连接异常: ' + err, 'error');
                        });
                    }, 1500);
                } else {
                    showToast('❌ 启动 Chrome 失败: ' + res.error, 'error');
                }
            }).catch(err => {
                showToast('❌ 启动异常: ' + err, 'error');
            });
        }

        function onReceiveMonitorData(prompt, respA, respB) {
            document.getElementById('predictor-prompt').value = prompt;
            document.getElementById('response-a').value = respA;
            document.getElementById('response-b').value = respB;

            // 如果当前隐藏在托盘，捕获到数据后自动展开判定小窗。
            if (windowMode === 'tray') {
                showCompactWindow();
            }

            showToast('📡 自动捕获到会话，正在盲猜判定...', 'success');
            runPrediction();
        }

        function onAutoCollectSaved(modelA, modelB) {
            showToast(`📥 自动采样录入成功！\\n- 助手 A 真实归属 -> ${modelA}\\n- 助手 B 真实归属 -> ${modelB}`, 'success');
            
            if (currentWorkspace) {
                window.pywebview.api.load_dataset(currentWorkspace).then(res => {
                    if (res.success) {
                        dataset = res.data;
                        renderTable();
                    }
                }).catch(err => console.error("Error loading dataset on auto collect:", err));
            }
        }

        // ==========================================
        // 📁 工作目录切换
        // ==========================================

        function selectWorkspace() {
            window.pywebview.api.select_directory().then(res => {
                if (res.success) {
                    currentWorkspace = res.dir_path;
                    window.pywebview.api.save_last_workspace(currentWorkspace).catch(err => console.error(err));
                    
                    document.getElementById('empty-workspace').style.display = 'none';
                    loadWorkspaceData(currentWorkspace);
                    showToast('✅ 工作区目录加载：' + currentWorkspace, 'success');
                } else if (res.error) {
                    showToast('❌ 选择目录失败: ' + res.error, 'error');
                }
            }).catch(err => {
                showToast('❌ 选择目录失败: ' + err, 'error');
            });
        }

        function loadWorkspaceData(path) {
            document.getElementById('top-workspace-path').innerText = path;
            document.getElementById('top-workspace-path').title = path;
            
            return window.pywebview.api.load_dataset(path).then(res => {
                if (res.success) {
                    dataset = res.data;
                    renderTable();
                    
                    window.pywebview.api.load_settings(path).then(settingsRes => {
                        if (settingsRes.success) {
                            fingerprints = settingsRes.fingerprints;
                            renderFingerprintEditor();
                            showToast('📦 数据集与指纹库载入成功', 'success');
                        }
                    }).catch(err => console.error(err));
                } else {
                    dataset = [];
                    renderTable();
                    showToast('❌ 加载数据失败: ' + res.error, 'error');
                }
            }).catch(err => {
                dataset = [];
                renderTable();
                showToast('❌ 加载数据失败: ' + err, 'error');
            });
        }

        function showToast(message, type = 'success') {
            const toast = document.getElementById('toast-notify');
            const icon = document.getElementById('toast-icon');
            const msg = document.getElementById('toast-message');
            
            msg.innerText = message;
            if (type === 'success') {
                icon.className = 'toast-icon success';
                icon.innerHTML = '✔';
            } else {
                icon.className = 'toast-icon error';
                icon.innerHTML = '✖';
            }
            
            toast.classList.add('active');
            setTimeout(() => { toast.classList.remove('active'); }, 3000);
        }

        function clickSidebarTab(tabId, element) {
            document.querySelectorAll('.view-pane').forEach(pane => {
                pane.classList.remove('active');
            });
            document.getElementById(tabId).classList.add('active');
            document.querySelectorAll('.nav-item').forEach(item => {
                item.classList.remove('active');
            });
            element.classList.add('active');
        }

        function toggleCollapsibleManual() {
            const body = document.getElementById('collapsible-manual-body');
            const icon = document.getElementById('collapsible-toggle-icon');
            if (!isCollapsibleManualOpen) {
                isCollapsibleManualOpen = true;
                body.style.display = 'block';
                icon.innerText = '▼';
            } else {
                isCollapsibleManualOpen = false;
                body.style.display = 'none';
                icon.innerText = '▶';
            }
        }

        // ==========================================
        // 🔮 盲猜判定仪匹配打分
        // ==========================================

        function pasteText(textareaId) {
            if (!navigator.clipboard || !navigator.clipboard.readText) {
                showToast('❌ 浏览器环境限制剪贴板访问，请使用 Ctrl+V 手动粘贴', 'error');
                return;
            }
            navigator.clipboard.readText().then(text => {
                document.getElementById(textareaId).value = text;
                showToast('📋 粘贴成功');
            }).catch(() => {
                showToast('❌ 读取失败，请 Ctrl+V 粘贴', 'error');
            });
        }

        function handlePromptInput(input) {
            const val = input.value.trim().toLowerCase();
            const box = document.getElementById('autocomplete-box');
            box.innerHTML = '';
            
            if (!val) {
                box.style.display = 'none';
                return;
            }

            const uniquePrompts = [...new Set(dataset.map(item => item.prompt))];
            const filtered = uniquePrompts.filter(p => p.toLowerCase().includes(val)).slice(0, 5);

            if (filtered.length === 0) {
                box.style.display = 'none';
                return;
            }

            filtered.forEach(p => {
                const itemEl = document.createElement('div');
                itemEl.className = 'autocomplete-item';
                itemEl.innerText = p;
                itemEl.onclick = () => {
                    input.value = p;
                    box.style.display = 'none';
                };
                box.appendChild(itemEl);
            });
            box.style.display = 'block';
        }

        function hideAutocomplete() {
            setTimeout(() => {
                document.getElementById('autocomplete-box').style.display = 'none';
            }, 200);
        }

        function runPrediction() {
            const prompt = document.getElementById('predictor-prompt').value.trim();
            const respA = document.getElementById('response-a').value.trim();
            const respB = document.getElementById('response-b').value.trim();

            if (!prompt) {
                showToast('⚠️ 请输入测试问题', 'error');
                return;
            }
            if (!respA || !respB) {
                showToast('⚠️ 请同时录入 A/B 的回复', 'error');
                return;
            }

            document.getElementById('mini-results-board').style.display = 'grid';
            
            const cardA = document.getElementById('mini-card-a');
            const cardB = document.getElementById('mini-card-b');
            cardA.classList.add('scanning');
            cardB.classList.add('scanning');

            const predictorSettings = {
                prompt_similarity_weight: config.wResp / 100,
                response_similarity_weight: config.wResp / 100,
                fingerprint_weight: config.wFinger / 100,
                similarity_threshold: config.simThreshold / 100,
                fingerprints: fingerprints
            };

            window.pywebview.api.predict_models(prompt, respA, respB, predictorSettings).then(res => {
                setTimeout(() => {
                    cardA.classList.remove('scanning');
                    cardB.classList.remove('scanning');
                    
                    if (res.success) {
                        renderPredictionResults(res);
                    } else {
                        showToast('❌ 判定错误: ' + res.error, 'error');
                    }
                }, 500);
            }).catch(err => {
                cardA.classList.remove('scanning');
                cardB.classList.remove('scanning');
                showToast('❌ 判定服务异常: ' + err, 'error');
            });
        }

        function renderPredictionResults(res) {
            const containerA = document.getElementById('mini-prob-container-a');
            containerA.innerHTML = '';
            res.predictions_a.forEach(pred => {
                containerA.appendChild(createProbabilityBar(pred.model, pred.probability, 'cyan'));
            });

            const evidenceBoxA = document.getElementById('mini-evidence-list-a');
            renderEvidenceList(evidenceBoxA, res.evidence_a);

            const containerB = document.getElementById('mini-prob-container-b');
            containerB.innerHTML = '';
            res.predictions_b.forEach(pred => {
                containerB.appendChild(createProbabilityBar(pred.model, pred.probability, 'purple'));
            });

            const evidenceBoxB = document.getElementById('mini-evidence-list-b');
            renderEvidenceList(evidenceBoxB, res.evidence_b);
        }

        function renderEvidenceList(container, evidenceItems) {
            const maxVisible = 8;
            const items = Array.isArray(evidenceItems) ? evidenceItems : [];
            container.innerHTML = '';
            items.slice(0, maxVisible).forEach(ev => {
                container.appendChild(createEvidenceItem(ev));
            });
            if (items.length > maxVisible) {
                container.appendChild(createEvidenceItem(`📎 另有 ${items.length - maxVisible} 条证据已折叠`));
            }
        }

        function createProbabilityBar(modelName, percent, colorType) {
            const wrapper = document.createElement('div');
            wrapper.className = 'prob-bar-container';
            wrapper.innerHTML = `
                <div class="prob-labels">
                    <span class="prob-name">${modelName}</span>
                    <span class="prob-val" style="color:var(--${colorType})">${percent}%</span>
                </div>
                <div class="prob-bg">
                    <div class="prob-fill prob-fill-${colorType}" style="width: 0%"></div>
                </div>
            `;
            setTimeout(() => {
                wrapper.querySelector('.prob-fill').style.width = percent + '%';
            }, 100);
            return wrapper;
        }

        function createEvidenceItem(text) {
            const el = document.createElement('li');
            el.className = 'evidence-item-mini';
            if (text.includes('🎯') || text.includes('📊')) {
                el.className += ' highlight';
            }
            el.innerText = text;
            return el;
        }

        // ==========================================
        // 📦 采样库数据集维护部分
        // ==========================================

        function importSamples() {
            if (!currentWorkspace) {
                showToast('⚠️ 请先关联采样工作区', 'error');
                return;
            }
            window.pywebview.api.import_samples(currentWorkspace).then(res => {
                if (res.success) {
                    dataset = res.data;
                    renderTable();
                    showToast(`导入完成：新增 ${res.added} 条，跳过重复 ${res.skipped} 条`, 'success');
                } else if (res.error && !res.error.includes('未选择')) {
                    showToast('❌ ' + res.error, 'error');
                }
            }).catch(err => {
                showToast('❌ 导入服务异常: ' + err, 'error');
            });
        }

        function exportSamples() {
            if (!currentWorkspace) {
                showToast('⚠️ 请先关联采样工作区', 'error');
                return;
            }
            window.pywebview.api.export_samples(currentWorkspace).then(res => {
                if (res.success) {
                    showToast(`导出完成：${res.count} 条采样`, 'success');
                } else if (res.error && !res.error.includes('未选择')) {
                    showToast('❌ ' + res.error, 'error');
                }
            }).catch(err => {
                showToast('❌ 导出服务异常: ' + err, 'error');
            });
        }
        
        function renderTable() {
            const query = document.getElementById('dataset-search').value.trim().toLowerCase();
            const tbody = document.getElementById('dataset-table-body');
            tbody.innerHTML = '';

            const filtered = dataset.filter(item => {
                const promptVal = item.prompt || "";
                const modelVal = item.model || "";
                const responseVal = item.response || "";
                const tagsVal = item.tags || [];
                return (
                    promptVal.toLowerCase().includes(query) ||
                    modelVal.toLowerCase().includes(query) ||
                    responseVal.toLowerCase().includes(query) ||
                    tagsVal.some(t => (t || "").toLowerCase().includes(query))
                );
            });

            document.getElementById('dataset-count').innerText = `加载 ${filtered.length} / ${dataset.length} 个`;

            if (filtered.length === 0) {
                tbody.innerHTML = `<tr><td colspan="5" style="text-align:center; color:var(--text-muted); padding:16px;">工作区暂无采样数据</td></tr>`;
                return;
            }

            filtered.forEach(item => {
                const tr = document.createElement('tr');
                const tagsHtml = item.tags ? item.tags.map(t => `<span class="tag-badge">${t}</span>`).join('') : '';
                const promptVal = item.prompt || "";
                const responseVal = item.response || "";
                const modelVal = item.model || "未知";
                const respSummary = responseVal.length > 30 ? responseVal.substring(0, 30) + '...' : responseVal;

                tr.innerHTML = `
                    <td><div class="table-prompt-cell" title="${promptVal}">${promptVal}</div></td>
                    <td><span class="table-model-badge">${modelVal}</span></td>
                    <td style="color:var(--text-secondary);" title="${responseVal}">${respSummary}</td>
                    <td><div style="display:flex; gap:3px;">${tagsHtml}</div></td>
                    <td>
                        <div class="actions-cell">
                            <button class="btn-action-icon" title="编辑" onclick="showEditSampleDrawer(${item.id})">
                                <svg viewBox="0 0 24 24"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7M18.5 2.5a2.121 2.121 0 1 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>
                            </button>
                            <button class="btn-action-icon delete" title="删除" onclick="deleteSample(${item.id})">
                                <svg viewBox="0 0 24 24"><path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M10 11v6M14 11v6"/></svg>
                            </button>
                        </div>
                    </td>
                `;
                tbody.appendChild(tr);
            });
        }

        function showAddSampleDrawer() {
            document.getElementById('drawer-title').innerText = '新增采样数据';
            document.getElementById('form-id').value = '';
            document.getElementById('form-prompt').value = '';
            document.getElementById('form-model').value = '';
            document.getElementById('form-response').value = '';
            document.getElementById('form-tags').value = '';
            
            document.getElementById('drawer-overlay').classList.add('active');
            document.getElementById('drawer').classList.add('active');
        }

        function showEditSampleDrawer(id) {
            const sample = dataset.find(item => item.id === id);
            if (!sample) return;

            document.getElementById('drawer-title').innerText = '编辑采样数据';
            document.getElementById('form-id').value = sample.id;
            document.getElementById('form-prompt').value = sample.prompt;
            document.getElementById('form-model').value = sample.model;
            document.getElementById('form-response').value = sample.response;
            document.getElementById('form-tags').value = sample.tags ? sample.tags.join(', ') : '';

            document.getElementById('drawer-overlay').classList.add('active');
            document.getElementById('drawer').classList.add('active');
        }

        function closeDrawer() {
            document.getElementById('drawer-overlay').classList.remove('active');
            document.getElementById('drawer').classList.remove('active');
        }

        function submitSampleForm() {
            const id = document.getElementById('form-id').value;
            const prompt = document.getElementById('form-prompt').value.trim();
            const model = document.getElementById('form-model').value.trim();
            const response = document.getElementById('form-response').value.trim();
            const tagsInput = document.getElementById('form-tags').value.trim();

            if (!prompt || !model || !response) {
                showToast('⚠️ 信息不完整', 'error');
                return;
            }

            const tags = tagsInput ? tagsInput.split(',').map(t => t.trim()).filter(t => t) : [];

            const sample = {
                id: id ? parseInt(id) : null,
                prompt,
                model,
                response,
                tags
            };

            window.pywebview.api.save_sample(currentWorkspace, sample).then(res => {
                if (res.success) {
                    dataset = res.data;
                    renderTable();
                    closeDrawer();
                    showToast('✅ 数据已保存');
                } else {
                    showToast('❌ 保存失败: ' + res.error, 'error');
                }
            }).catch(err => {
                showToast('❌ 保存服务异常: ' + err, 'error');
            });
        }

        function deleteSample(id) {
            if (confirm('确定删除该采样记录吗？')) {
                window.pywebview.api.delete_sample(currentWorkspace, id).then(res => {
                    if (res.success) {
                        dataset = res.data;
                        renderTable();
                        showToast('🗑️ 删除成功');
                    } else {
                        showToast('❌ 删除失败: ' + res.error, 'error');
                    }
                }).catch(err => {
                    showToast('❌ 删除服务异常: ' + err, 'error');
                });
            }
        }

        // ==========================================
        // ⚙ 权重滑块与模型特征指纹
        // ==========================================
        
        function updateSliderVal(type, val) {
            if (type === 'sim-threshold') {
                config.simThreshold = parseInt(val);
                document.getElementById('val-sim-threshold').innerText = val + '%';
            } else if (type === 'w-resp') {
                config.wResp = parseInt(val);
                document.getElementById('val-w-resp').innerText = val + '%';
            } else if (type === 'w-finger') {
                config.wFinger = parseInt(val);
                document.getElementById('val-w-finger').innerText = val + '%';
            }
        }

        function renderFingerprintEditor() {
            const container = document.getElementById('fingerprints-list-box');
            container.innerHTML = '';

            Object.entries(fingerprints).forEach(([modelName, keywords]) => {
                const item = document.createElement('div');
                item.className = 'fingerprint-edit-item';
                item.innerHTML = `
                    <span class="fp-name">${modelName}</span>
                    <input type="text" class="fp-input" data-model="${modelName}" value="${keywords.join(', ')}">
                `;
                container.appendChild(item);
            });
        }

        function saveFingerprints() {
            if (!currentWorkspace) {
                showToast('⚠️ 未选定工作区，无法保存配置', 'error');
                return;
            }
            const inputs = document.querySelectorAll('#fingerprints-list-box .fp-input');
            const newFp = {};

            inputs.forEach(input => {
                const model = input.dataset.model;
                const val = input.value.trim();
                newFp[model] = val ? val.split(',').map(w => w.trim()).filter(w => w) : [];
            });

            fingerprints = newFp;
            window.pywebview.api.save_settings(currentWorkspace, fingerprints).then(res => {
                if (res.success) {
                    showToast('💾 模型特征指纹已保存至工作区！');
                } else {
                    showToast('❌ 保存失败: ' + res.error, 'error');
                }
            }).catch(err => {
                showToast('❌ 保存特征指纹异常: ' + err, 'error');
            });
        }
    </script>
    </div> <!-- 闭合 app-window -->
</body>
</html>
"""

if __name__ == '__main__':
    api = ArenaDetectorApi()
    def on_webview_started(window):
        setup_system_tray(api)

    webview.create_window(
        title='Arena Detector',
        html=HTML_CONTENT,
        js_api=api,
        width=400,
        height=580,
        resizable=True,
        frameless=True,
        easy_drag=False,
        draggable=False,
        transparent=False,
        background_color='#0f141b',
        min_size=(400, 580),
        on_top=False
    )
    debug_enabled = os.environ.get("ARENA_DETECTOR_DEBUG", "").strip().lower() in {"1", "true", "yes", "on"}
    webview.start(on_webview_started, (webview.windows[0],), debug=debug_enabled)
    api.stop_auto_monitor()
    stop_system_tray()
