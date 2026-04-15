import flet as ft

class Sidebar(ft.Container):
    def __init__(self, on_change):
        super().__init__()
        self.width = 80
        self.padding = ft.padding.symmetric(vertical=20)
        self.on_change_callback = on_change
        
        self.content = ft.Column(
            controls=[
                ft.Container(
                    content=ft.Icon("all_inclusive", color="primary", size=28),
                    margin=ft.margin.only(bottom=30)
                ),
                ft.IconButton(icon="home", icon_size=26, tooltip="Ana Sayfa", 
                              icon_color="primary", on_click=lambda _: self._nav("home")),
                ft.IconButton(icon="bar_chart", icon_size=26, tooltip="İstatistik",
                              on_click=lambda _: self._nav("history")),
                ft.IconButton(icon="account_tree", icon_size=26, tooltip="Akışlar",
                              on_click=lambda _: self._nav("export")),
                ft.IconButton(icon="settings", icon_size=26, tooltip="Ayarlar",
                              on_click=lambda _: self._nav("settings")),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=10
        )

    def _nav(self, key):
        import asyncio
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self.on_change_callback(key))
        except RuntimeError:
            pass
