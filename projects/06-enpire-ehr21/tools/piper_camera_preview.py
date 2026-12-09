"""Local live camera viewer. Reuses DabaiCamera; never opens CAN or robot SDK.

Run: .venv/bin/python tools/piper_camera_preview.py --camera wrist --open
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from enpire.env.forge.piper.web.camera_preview import ConnectionTest as ConnectionTest
from enpire.env.forge.piper.web.camera_preview import Preview as Preview

PAGE = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Piper 相机实时预览</title>
<style>body{font:16px system-ui;background:#f3f6f5;color:#183b33;margin:24px auto;padding:0 20px;max-width:980px}button,select{font:inherit;padding:9px 14px;margin:4px;border:1px solid #b8cdc6;border-radius:7px;background:white}button{cursor:pointer}img{width:100%;max-width:960px;min-height:240px;object-fit:contain;background:#152620;border-radius:10px}#state{padding:12px 0}small{color:#536c64}label{white-space:nowrap}</style>
<h2>相机实时预览</h2><p>仅查看相机，不连接或控制机械臂。画面保持原始视角。</p>
<select id="camera"><option value="wrist">Wrist 腕部相机</option><option value="top">Top 外置相机</option></select>
<button id="connectCamera">连接 / 切换</button><button id="testCamera">测试连接并实时观测</button><button id="disconnectCamera">断开相机</button>
<label><input type="checkbox" id="board" checked>标注棋盘角点</label>
<p><small>选择 top 或 wrist 后测试：检查彩色与深度新帧约 3 秒，通过后保持实时预览。测试结果仅代表该次连接。</small></p><div id="testResults" role="status"></div>
<div id="state" role="status">正在读取相机状态…</div><img id="video" alt="实时相机画面" hidden><p><small>调整视角时查看 54 个内角点是否完整可见。采集验收图像前请先点击“断开相机”；终端 Ctrl+C 可退出整个程序。</small></p>
<script>
(() => {
  const video = document.querySelector('#video');
  const state = document.querySelector('#state');
  const camera = document.querySelector('#camera');
  const board = document.querySelector('#board');
  let busy = false;

  function renderStatus(s) {
    const results = document.querySelector('#testResults');
    results.replaceChildren();
    for (const role of ['top', 'wrist']) {
      const item = document.createElement('p');
      const t = s.tests?.[role];
      const labels = {testing:'测试中',passed:'连接正常',failed:'测试失败',cancelled:'测试已取消'};
      item.textContent = `${role}：${t ? labels[t.state] : '尚未测试'}${t ? ' · '+t.message : ''}${t?.checked_at ? ' · '+new Date(t.checked_at).toLocaleTimeString() : ''}`;
      results.append(item);
    }
    state.textContent = s.error || `${s.role || '相机'} · ${s.running ? (s.age_s === null ? '正在连接，等待首帧' : '预览中') : '已断开'} · ${s.fps.toFixed(1)} 帧/秒${s.running && s.board_enabled ? (s.corners === 54 ? ' · 已找到全部 54 个角点' : ' · 未找到完整棋盘') : ''}${s.running && s.age_s !== null && s.age_s > 1 ? ' · 画面已过期' : ''}`;
    if (!s.running || s.error || s.age_s === null) {
      video.removeAttribute('src');
      video.hidden = true;
    } else if (!video.hasAttribute('src')) {
      video.src = '/stream.mjpg?t=' + Date.now();
      video.hidden = false;
    }
  }

  async function sendCameraCommand(path, data) {
    if (busy) return;
    busy = true;
    document.querySelectorAll('button,select,input').forEach(el => el.disabled = true);
    state.textContent = path === '/stop' ? '正在断开相机…' : '正在更新相机…';
    if (path !== '/board') {
      video.removeAttribute('src');
      video.hidden = true;
    }
    try {
      const response = await fetch(path, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)});
      const result = await response.json();
      if (!response.ok) throw Error(result.error || '相机请求失败');
      renderStatus(result);
    } catch (error) {
      state.textContent = error.message;
    } finally {
      busy = false;
      document.querySelectorAll('button,select,input').forEach(el => el.disabled = false);
    }
  }

  async function refreshCameraStatus(initial = false) {
    if (busy) return;
    try {
      const response = await fetch('/status');
      if (!response.ok) throw Error('读取相机状态失败');
      const result = await response.json();
      if (busy) return;
      if (initial) {
        camera.value = result.role || 'top';
        board.checked = result.board_enabled;
      }
      renderStatus(result);
    } catch (error) {
      if (!busy) state.textContent = error.message;
    }
  }

  document.querySelector('#connectCamera').addEventListener('click', () => sendCameraCommand('/camera', {role:camera.value}));
  document.querySelector('#testCamera').addEventListener('click', () => sendCameraCommand('/test', {role:camera.value}));
  document.querySelector('#disconnectCamera').addEventListener('click', () => sendCameraCommand('/stop', {}));
  board.addEventListener('change', () => sendCameraCommand('/board', {enabled:board.checked}));
  refreshCameraStatus(true);
  setInterval(refreshCameraStatus, 700);
})();
</script></html>'''


def handler_for(preview):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, code, body, kind='application/json; charset=utf-8'):
            data = body.encode() if isinstance(body, str) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = self.path.split('?', 1)[0]
            if path == '/':
                self.reply(200, PAGE, 'text/html; charset=utf-8')
            elif path == '/status':
                self.reply(200, preview.status())
            elif path == '/stream.mjpg':
                self.send_response(200)
                self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=frame')
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                sequence = -1
                try:
                    while preview.status()['running']:
                        with preview.lock:
                            jpeg, current, at = preview.jpeg, preview.sequence, preview.at
                        if jpeg and current != sequence and at and time.monotonic()-at < 1:
                            self.wfile.write(b'--frame\r\nContent-Type: image/jpeg\r\nContent-Length: '+str(len(jpeg)).encode()+b'\r\n\r\n'+jpeg+b'\r\n')
                            self.wfile.flush()
                            sequence = current
                        time.sleep(.03)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                self.close_connection = True
            else:
                self.reply(404, {'error': 'Not found'})

        def do_POST(self):
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 1024 or not self.headers.get('Content-Type', '').startswith('application/json'):
                    raise ValueError('Expected small JSON request')
                data = json.loads(self.rfile.read(length))
                if self.path == '/camera':
                    preview.start(data['role'])
                elif self.path == '/test':
                    preview.start(data['role'], test=True)
                elif self.path == '/stop':
                    preview.stop()
                elif self.path == '/board':
                    if type(data.get('enabled')) is not bool:
                        raise ValueError('enabled must be boolean')
                    with preview.lock:
                        preview.board_enabled = data['enabled']
                else:
                    self.reply(404, {'error': 'Not found'})
                    return
                self.reply(200, preview.status())
            except (ValueError, KeyError, RuntimeError) as exc:
                self.reply(400, {'error': str(exc)})
    return Handler


def main():
    parser = argparse.ArgumentParser(description='Dabai 实时视频预览（仅相机，不连接机械臂）')
    parser.add_argument('--station', type=Path, default=Path(__file__).resolve().parents[1]/'.local/stations/piper.yaml')
    parser.add_argument('--camera', choices=('wrist', 'top'), default='wrist')
    parser.add_argument('--port', type=int, default=18735)
    parser.add_argument('--open', action='store_true', help='自动打开浏览器')
    parser.add_argument('--no-auto-connect', action='store_true', help='仅启动网页，点击连接后才打开相机')
    parser.add_argument('--no-board', action='store_true', help='关闭棋盘检测以提高预览帧率')
    args = parser.parse_args()
    import yaml
    station = args.station.resolve()
    config = yaml.safe_load(station.read_text())
    preview = Preview((station.parent/config['orbbec_sdk']).resolve(), config['cameras'], board=not args.no_board)
    server = ThreadingHTTPServer(('127.0.0.1', args.port), handler_for(preview))
    server.daemon_threads = True
    url = f'http://127.0.0.1:{server.server_port}/'
    try:
        if args.no_auto_connect:
            preview.role = args.camera
        else:
            preview.start(args.camera)
        print(f'相机预览：{url}  |  Ctrl+C 退出；未连接机械臂。', flush=True)
        if args.open:
            webbrowser.open(url)
        server.serve_forever(poll_interval=.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        preview.stop()


if __name__ == '__main__':
    main()
