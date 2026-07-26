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
        ("r", "refresh_list", "Odśwież")
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="downloads-pane"):
            yield Label("Aktywne i Zakończone Pobierania", classes="title-label")
            yield DataTable(id="downloads-table", cursor_type="row")
        yield Footer(show_command_palette=False)

    def on_mount(self) -> None:
        table = self.query_one(DataTable)
        table.add_columns("Plik", "Status", "Postęp", "Prędkość", "Pozostało")
        self.timer = self.set_interval(1.0, self.update_table)
        self.update_table()

    def update_table(self):
        table = self.query_one(DataTable)
        table.clear()
        
        # Add all active downloads
        for filename, dl in dl_tracker.get_active_downloads().items():
            eta = dl_tracker.get_eta_for(dl)
            table.add_row(
                filename,
                f"[yellow]{dl['state']}[/yellow]",
                f"{dl['percent']}%",
                format_speed(dl['speed']),
                eta if eta else "--:--",
                key=f"active_{filename}"
            )
            
        # Add history
        for i, item in enumerate(dl_tracker.get_history()):
            color = "green" if item['state'] == "finished" else "red" if item['state'] in ("broken", "error") else "white"
            table.add_row(
                item['filename'],
                f"[{color}]{item['state']}[/{color}]",
                f"{item['percent']}%",
                format_speed(item['speed']),
                "",
                key=f"hist_{i}"
            )
            
    def action_refresh_list(self):
        self.update_table()
