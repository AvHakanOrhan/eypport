import flet as ft
from .sidebar import Sidebar
from .metadata_panel import MetadataPanel
from .viewer_panel import ViewerPanel
from .status_bar import StatusBar

class AppLayout(ft.Row):
    def __init__(self, on_nav_change, on_file_select):
        super().__init__()
        self.spacing = 0
        self.expand = True
        
        self.sidebar = Sidebar(on_nav_change)
        self.metadata_panel = MetadataPanel(on_file_select)
        self.viewer_panel = ViewerPanel()
        self.status_bar = StatusBar()
        
        self.content_area = ft.Column([
            ft.Row([
                self.metadata_panel,
                ft.VerticalDivider(width=1),
                self.viewer_panel
            ], expand=True, spacing=0),
            self.status_bar
        ], expand=True, spacing=0)

        self.controls = [
            self.sidebar,
            ft.VerticalDivider(width=1),
            self.content_area
        ]
