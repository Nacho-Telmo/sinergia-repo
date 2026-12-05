#!/usr/bin/env python3
import html
import json
import re
import sys
import urllib.parse
import urllib.request
from PyQt6.QtCore import QDir, QProcess, QThread, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)


def extract_spotify_playlist_id(url: str) -> str | None:
    url = url.strip()
    match = re.search(r"open\.spotify\.com/(?:intl-[a-z-]+/)?playlist/([A-Za-z0-9]+)", url)
    if match:
        return match.group(1)
    uri_match = re.match(r"^spotify:playlist:([A-Za-z0-9]+)$", url)
    if uri_match:
        return uri_match.group(1)
    return None


class SpotifyPlaylistWorker(QThread):
    """Intenta extraer pares 'Artista - Canción' de una playlist pública de Spotify."""

    tracks_ready = pyqtSignal(str, list, str)

    def __init__(self, playlist_id: str):
        super().__init__()
        self.playlist_id = playlist_id

    def run(self):
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/128.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "es-AR,es;q=0.9,en;q=0.8",
        }
        tracks: list[str] = []
        playlist_name = f"Spotify Playlist ({self.playlist_id})"

        # 1. Intentar leer el embed público de Spotify (suele incluir JSON con tracks)
        try:
            embed_url = f"https://open.spotify.com/embed/playlist/{self.playlist_id}"
            req = urllib.request.Request(embed_url, headers=headers)
            with urllib.request.urlopen(req, timeout=12) as resp:
                raw_html = resp.read().decode("utf-8", errors="ignore")

            next_data_match = re.search(
                r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
                raw_html,
                re.DOTALL,
            )
            if next_data_match:
                data = json.loads(next_data_match.group(1))
                self._collect_tracks_from_json(data, tracks)
                title_match = re.search(r"<title>(.*?)</title>", raw_html, re.DOTALL)
                if title_match:
                    playlist_name = html.unescape(title_match.group(1)).strip()

            if not tracks:
                # Fallback regex sobre título y artistas si cambia la estructura del JSON
                song_titles = re.findall(r'"name"\s*:\s*"([^"]+)"', raw_html)
                if song_titles:
                    for t in song_titles[:100]:
                        clean = html.unescape(t).strip()
                        if clean and clean.lower() not in {"spotify", "playlist"}:
                            tracks.append(clean)
        except Exception as e:
            self.tracks_ready.emit(playlist_name, [], f"No se pudo leer la lista de Spotify: {e}")
            return

        # Deduplicar preservando orden
        seen = set()
        unique_tracks = []
        for item in tracks:
            key = item.lower()
            if key not in seen:
                seen.add(key)
                unique_tracks.append(item)

        if not unique_tracks:
            self.tracks_ready.emit(
                playlist_name,
                [],
                "Spotify no expuso las pistas de esta lista (puede ser privada o requerir API).",
            )
            return

        self.tracks_ready.emit(playlist_name, unique_tracks, "")

    def _collect_tracks_from_json(self, node, out: list[str]):
        if isinstance(node, dict):
            # Estructura típica de trackList en embed
            if "trackList" in node and isinstance(node["trackList"], list):
                for item in node["trackList"]:
                    if isinstance(item, dict):
                        title = (item.get("title") or "").strip()
                        subtitle = (item.get("subtitle") or "").strip()
                        if title and subtitle:
                            out.append(f"{subtitle} - {title}")
                        elif title:
                            out.append(title)
            for v in node.values():
                self._collect_tracks_from_json(v, out)
        elif isinstance(node, list):
            for item in node:
                self._collect_tracks_from_json(item, out)


class SinergiaYTDLPWindow(QWidget):

    def __init__(self):
        super().__init__()
        self.process = None
        self.spotify_worker = None
        self.queue: list[str] = []
        self.total_queue = 0
        self.current_index = 0
        self.base_options: list[str] = []
        self.initUI()

    def initUI(self):
        self.setWindowTitle("Sinergia YT-DLP Manager")
        self.resize(750, 680)

        main_layout = QVBoxLayout()

        # 1. URL de entrada
        url_layout = QHBoxLayout()
        url_label = QLabel("URL del video/playlist:")
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText(
            "https://www.youtube.com/watch?v=... o playlist de Spotify"
        )
        url_layout.addWidget(url_label)
        url_layout.addWidget(self.url_input)
        main_layout.addLayout(url_layout)

        # 2. Selector de formato, Calidad de video y Directorio de salida
        options_layout = QVBoxLayout()

        row1_layout = QHBoxLayout()
        format_label = QLabel("Formato:")
        self.format_combo = QComboBox()
        self.format_combo.addItems([
            "Video MP4",
            "Solo Audio MP3",
            "Solo Audio FLAC (Alta calidad)",
        ])
        self.format_combo.currentIndexChanged.connect(self.toggle_quality_selector)

        quality_label = QLabel("Calidad de video:")
        self.quality_combo = QComboBox()
        self.quality_combo.addItems([
            "Mejor calidad disponible (Automática)",
            "Forzar Máximo 1080p (FHD)",
            "Forzar Máximo 720p (HD)",
            "Forzar Máximo 480p (SD)",
        ])

        row1_layout.addWidget(format_label)
        row1_layout.addWidget(self.format_combo)
        row1_layout.addWidget(quality_label)
        row1_layout.addWidget(self.quality_combo)
        options_layout.addLayout(row1_layout)

        row2_layout = QHBoxLayout()
        dir_label = QLabel("Guardar en:")
        self.dir_input = QLineEdit()
        self.dir_input.setText(QDir.homePath() + "/Descargas")

        self.browse_btn = QPushButton("Explorar...")
        self.browse_btn.clicked.connect(self.select_output_dir)

        self.open_dir_btn = QPushButton("📂 Abrir")
        self.open_dir_btn.setToolTip("Abrir carpeta de descargas")
        self.open_dir_btn.clicked.connect(self.open_output_dir)

        row2_layout.addWidget(dir_label)
        row2_layout.addWidget(self.dir_input)
        row2_layout.addWidget(self.browse_btn)
        row2_layout.addWidget(self.open_dir_btn)
        options_layout.addLayout(row2_layout)

        main_layout.addLayout(options_layout)

        # 3. Opciones adicionales (Miniaturas y Organización)
        options_extra_layout = QVBoxLayout()

        thumb_layout = QHBoxLayout()
        self.chk_thumb = QCheckBox("Descargar miniatura")
        self.chk_embed_thumb = QCheckBox(
            "Incrustar miniatura en el archivo (Carátula)"
        )
        self.chk_embed_thumb.setChecked(True)
        thumb_layout.addWidget(self.chk_thumb)
        thumb_layout.addWidget(self.chk_embed_thumb)
        thumb_layout.addStretch()

        org_layout = QHBoxLayout()
        self.chk_organize = QCheckBox("Organizar en carpetas (Artista / Álbum)")
        self.chk_organize.setChecked(True)
        org_layout.addWidget(self.chk_organize)
        org_layout.addStretch()

        options_extra_layout.addLayout(thumb_layout)
        options_extra_layout.addLayout(org_layout)
        main_layout.addLayout(options_extra_layout)

        # 4. Barra de progreso visual
        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        self.progress_bar.setStyleSheet(
            "QProgressBar { border: 2px solid #444; border-radius: 5px; text-align:"
            " center; background: #222; color: white; }"
            "QProgressBar::chunk { background-color: #2e7d32; }"
        )
        main_layout.addWidget(self.progress_bar)

        # 5. Botón de descarga
        self.download_btn = QPushButton("Iniciar Descarga")
        self.download_btn.setStyleSheet(
            "background-color: #2e7d32; color: white; font-weight: bold; padding:"
            " 10px;"
        )
        self.download_btn.clicked.connect(self.start_download)
        main_layout.addWidget(self.download_btn)

        # 6. Consola de registro en tiempo real
        self.console = QTextEdit()
        self.console.setReadOnly(True)
        self.console.setStyleSheet(
            "background-color: #1e1e1e; color: #00ff00; font-family: monospace;"
        )
        main_layout.addWidget(self.console)

        self.setLayout(main_layout)

    def toggle_quality_selector(self, index):
        self.quality_combo.setEnabled(index == 0)

    def select_output_dir(self):
        dir_path = QFileDialog.getExistingDirectory(
            self, "Seleccionar carpeta de destino"
        )
        if dir_path:
            self.dir_input.setText(dir_path)

    def open_output_dir(self):
        dir_path = self.dir_input.text().strip()
        if dir_path:
            url = QUrl.fromLocalFile(dir_path)
            QDesktopServices.openUrl(url)
        else:
            self.console.append(
                "⚠️ La ruta de la carpeta de destino está vacía.\n"
            )

    def _build_base_options(self, output_dir: str) -> list[str]:
        cmd_args = []
        selected_format = self.format_combo.currentIndex()
        selected_quality = self.quality_combo.currentIndex()

        if selected_format == 0:  # Video MP4
            if selected_quality == 1:
                format_selector = "bv*[height<=1080]+ba/b[height<=1080] / bv*+ba/b"
            elif selected_quality == 2:
                format_selector = "bv*[height<=720]+ba/b[height<=720] / bv*+ba/b"
            elif selected_quality == 3:
                format_selector = "bv*[height<=480]+ba/b[height<=480] / bv*+ba/b"
            else:
                format_selector = "bv*+ba/b"

            cmd_args.extend([
                "-f",
                format_selector,
                "--merge-output-format",
                "mp4",
                "-P",
                output_dir,
            ])

        elif selected_format == 1:  # Audio MP3
            cmd_args.extend([
                "-x",
                "--audio-format",
                "mp3",
                "--audio-quality",
                "0",
                "-P",
                output_dir,
            ])

        elif selected_format == 2:  # Audio FLAC
            cmd_args.extend([
                "-x",
                "--audio-format",
                "flac",
                "-P",
                output_dir,
            ])

        if self.chk_organize.isChecked():
            cmd_args.extend([
                "-o",
                "%(artist|uploader)s/%(album|playlist_title)s/%(title)s.%(ext)s",
            ])

        if self.chk_thumb.isChecked():
            cmd_args.append("--write-thumbnail")
        if self.chk_embed_thumb.isChecked():
            cmd_args.append("--embed-thumbnail")

        return cmd_args

    def start_download(self):
        url = self.url_input.text().strip()
        output_dir = self.dir_input.text().strip()

        if not url:
            self.console.append("❌ Error: Ingresá una URL válida.\n")
            return

        if not output_dir:
            self.console.append("❌ Error: Ingresá una carpeta de destino válida.\n")
            return

        if self.process and self.process.state() != QProcess.ProcessState.NotRunning:
            self.console.append("⚠️ Ya hay una descarga en curso.\n")
            return

        if self.spotify_worker and self.spotify_worker.isRunning():
            self.console.append("⚠️ Ya se está leyendo una lista de Spotify.\n")
            return

        self.progress_bar.setValue(0)
        self.base_options = self._build_base_options(output_dir)

        playlist_id = extract_spotify_playlist_id(url)
        if playlist_id:
            self.download_btn.setEnabled(False)
            self.console.append(
                f"🎵 Lista de Spotify detectada ({playlist_id}). Extrayendo pistas para buscar en YouTube...\n"
            )
            self.spotify_worker = SpotifyPlaylistWorker(playlist_id)
            self.spotify_worker.tracks_ready.connect(self._on_spotify_tracks_ready)
            self.spotify_worker.start()
            return

        if "open.spotify.com" in url or url.startswith("spotify:"):
            self.console.append(
                "⚠️ Enlace de Spotify detectado, pero no es una lista de reproducción compatible.\n"
            )
            return

        self.queue = [url]
        self.total_queue = 1
        self.current_index = 0
        self.download_btn.setEnabled(False)
        self._launch_next_in_queue()

    def _on_spotify_tracks_ready(self, playlist_name: str, tracks: list[str], error_msg: str):
        if error_msg or not tracks:
            self.console.append(f"❌ {error_msg or 'No se encontraron pistas en la lista.'}\n")
            self.download_btn.setEnabled(True)
            return

        self.console.append(
            f"✅ '{playlist_name}': se encontraron {len(tracks)} pista(s). Iniciando descarga vía YouTube...\n"
        )
        self.queue = [f"ytsearch1:{track}" for track in tracks]
        self.total_queue = len(self.queue)
        self.current_index = 0
        self._launch_next_in_queue()

    def _launch_next_in_queue(self):
        if not self.queue:
            self.progress_bar.setValue(100)
            self.console.append("\n✅ ¡Proceso de descarga finalizado!\n")
            self.download_btn.setEnabled(True)
            return

        target = self.queue.pop(0)
        self.current_index += 1
        cmd_args = list(self.base_options) + [target]

        self.console.append(
            f"🚀 [{self.current_index}/{self.total_queue}] Ejecutando: yt-dlp {' '.join(cmd_args)}\n"
        )

        self.process = QProcess(self)
        self.process.setProcessChannelMode(
            QProcess.ProcessChannelMode.MergedChannels
        )
        self.process.readyReadStandardOutput.connect(self.handle_stdout)
        self.process.finished.connect(self.download_finished)
        self.process.start("yt-dlp", cmd_args)

    def handle_stdout(self):
        if not self.process:
            return
        data = self.process.readAllStandardOutput()
        output = bytes(data).decode("utf-8", errors="ignore")
        self.console.insertPlainText(output)
        self.console.verticalScrollBar().setValue(
            self.console.verticalScrollBar().maximum()
        )

        match = re.search(r"\[download\]\s+([\d\.]+)%", output)
        if match:
            try:
                track_pct = float(match.group(1))
                overall_pct = ((self.current_index - 1) + (track_pct / 100.0)) / max(self.total_queue, 1) * 100.0
                self.progress_bar.setValue(int(overall_pct))
            except ValueError:
                pass

    def download_finished(self, exit_code: int, exit_status: QProcess.ExitStatus):
        ok = exit_status == QProcess.ExitStatus.NormalExit and exit_code == 0
        if not ok:
            self.console.append(
                f"\n⚠️ La pista/elemento {self.current_index}/{self.total_queue} terminó con error (código {exit_code}).\n"
            )

        if self.queue:
            self._launch_next_in_queue()
        else:
            if ok or self.total_queue > 1:
                self.progress_bar.setValue(100)
                self.console.append("\n✅ ¡Proceso de descarga finalizado!\n")
            else:
                self.progress_bar.setValue(0)
                self.console.append("\n❌ La descarga falló.\n")
            self.download_btn.setEnabled(True)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = SinergiaYTDLPWindow()
    window.show()
    sys.exit(app.exec())
