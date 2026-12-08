from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Label, DataTable, Footer

from tui.trackers import dl_tracker

def format_speed(speed) -> str:
    if not speed:
        return ""
    speed_str = str(speed).strip()
    if not speed_str or speed_str in ("0", "0.0", "0.00"):
        return ""
    if "x" in speed_str.lower():
        return speed_str
    return f"{speed_str} MB/s"

class DownloadsScreen(Screen):
    BINDINGS = [
        ("escape", "app.pop_screen", "Powrót"),
        ("r", "refresh_list", "Odśwież"),
        ("s", "stop_download", "Zatrzymaj"),
        ("c", "resume_download", "Wznów"),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="downloads-pane"):
            yield Label("Aktywne i Zakończone Pobierania", classes="title-label")
            yield DataTable(id="downloads-table", cursor_type="row")
        yield Footer(show_command_palette=False)

    def on_mount(self) -> None:
        dl_tracker.restore_history()
        table = self.query_one(DataTable)
        table.add_columns("Plik", "Status", "Postęp", "Prędkość", "Pozostało")
        self.timer = self.set_interval(1.0, self.update_table)
        self.update_table()

    def on_unmount(self):
        self.timer.stop()

    def update_table(self):
        table = self.query_one(DataTable)

        target_rows = {} # key -> tuple of 5 cell values

        # Add all active downloads
        for filename, dl in dl_tracker.get_active_downloads().items():
            eta = dl_tracker.get_eta_for(dl)
            row_key = f"active_{filename}"
            target_rows[row_key] = (
                filename,
                f"[yellow]{dl['state']}[/yellow]",
                f"{dl['percent']}%",
                format_speed(dl['speed']),
                eta if eta else "--:--",
            )

        # Add history
        for item in dl_tracker.get_history():
            fname = item.get('filename', '')
            row_key = f"hist_{fname}"
            color = "green" if item['state'] == "finished" else "red" if item['state'] in ("broken", "error") else "white"
            target_rows[row_key] = (
                fname,
                f"[{color}]{item['state']}[/{color}]",
                f"{item['percent']}%",
                format_speed(item['speed']),
                "",
            )

        existing_keys = set(k.value for k in table.rows.keys())
        target_keys = set(target_rows.keys())

        # Remove old rows that are no longer present
        for old_key in existing_keys - target_keys:
            table.remove_row(old_key)

        # Add or update rows
        col_keys = list(table.columns.keys())
        for r_key, vals in target_rows.items():
            if r_key in existing_keys:
                for col_idx, val in enumerate(vals):
                    if col_idx < len(col_keys):
                        table.update_cell(r_key, col_keys[col_idx], val, update_width=False)
            else:
                table.add_row(*vals, key=r_key)

    def action_refresh_list(self):
        self.update_table()

    def selected_record(self):
        from lib.ff import control, downloader
        table = self.query_one(DataTable)
        if not table.row_count:
            return None
        name = str(table.get_row_at(table.cursor_row)[0])
        downloader.prepareDatabase()
        with downloader.database_connection(control.downloadsFile) as connection:
            return connection.execute('SELECT filename, url, headers, dest, downloaded, state, id_downloading FROM download_manager WHERE filename=?', (name,)).fetchone()

    def action_stop_download(self):
        import xbmcgui
        record = self.selected_record()
        if record and record[5] not in ('finished', 'broken', 'stopped'):
            xbmcgui.Window(10000).setProperty(record[6], 'break')
            self.notify('Zatrzymywanie pobierania…')

    def action_resume_download(self):
        import xbmcgui
        from lib.ff import downloader
        record = self.selected_record()
        if not record or record[5] not in ('broken', 'stopped'):
            return
        name, url, headers, destination, done, _, identifier = record
        identifier = identifier or downloader._generate_download_id(name)
        window = xbmcgui.Window(10000)
        if not url or not destination or window.getProperty(identifier):
            return
        # Reserve the job before starting the worker so repeated keys cannot
        # create two writers. Resolving/preflight must not block the UI.
        window.setProperty(identifier, name)
        downloader.update(name, state='queued')
        self.app.run_worker(lambda: self.resume_record((name, url, headers, destination, done, identifier)),
                            thread=True, name=f'resume-{identifier}')
        self.notify('Wznawianie pobierania…')

    def resume_record(self, record):
        import xbmcgui
        from textual.worker import get_current_worker
        from lib.ff import downloader
        from lib.ff.log_utils import fflog_exc
        name, url, headers, destination, done, identifier = record
        window = xbmcgui.Window(10000)
        worker = get_current_worker()
        try:
            downloader.doDownload(url, destination, name, headers=headers,
                                  total=max(0, int(done or 0)), resume=True,
                                  display_manager=False, blocking=True,
                                  cancel_cb=lambda: window.getProperty(identifier) == 'break' or worker.is_cancelled)
        except Exception:
            fflog_exc()
            downloader.update(name, state='broken')
        finally:
            window.clearProperty(identifier)
