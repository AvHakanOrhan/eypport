import flet as ft

class StatusBar(ft.Container):
    def __init__(self):
        super().__init__()
        self.height = 36
        self.padding = ft.padding.symmetric(horizontal=20)
        
        self.status_icon = ft.Icon("fingerprint", size=16)
        self.status_text = ft.Text("Sistem Hazır", size=12, weight="w600")
        
        self.version_text = ft.Text("EYP 2.0", size=10, weight="bold")
        self.size_text = ft.Text("-", size=11)

        self.content = ft.Row([
            ft.Row([
                self.status_icon, 
                self.status_text,
                ft.VerticalDivider(width=15),
                self.version_text
            ], spacing=8),
            ft.Row([
                ft.Icon("sd_storage", size=14),
                self.size_text
            ], spacing=5)
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)

    def set_status(self, text, valid=None):
        self.status_text.value = text.upper()
        if valid is True:
            self.status_icon.icon = "verified_user"
            self.status_icon.color = "green"
            self.status_text.color = "green"
        elif valid is False:
            self.status_icon.icon = "gpp_bad"
            self.status_icon.color = "red"
            self.status_text.color = "red"
        else:
            self.status_icon.icon = "fingerprint"
            self.status_icon.color = None
            self.status_text.color = None
        self.update()

    def set_info(self, size_str):
        self.size_text.value = size_str
        self.update()
