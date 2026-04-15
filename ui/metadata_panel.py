import flet as ft
from engine.models import EYPPackage

class MetadataPanel(ft.Container):
    def __init__(self, on_file_select):
        super().__init__()
        self.width = 360
        self.padding = 20
        self.on_file_select = on_file_select
        
        self.doc_no = ft.Text("Seçili Paket Bekleniyor", size=18, weight="bold")
        self.date = ft.Text("-", size=13)
        self.subject = ft.Text("-", size=14, italic=True)
        self.urgency_badge = ft.Container(
            content=ft.Text("NORMAL", size=10, weight="bold", color="white"),
            padding=ft.padding.symmetric(horizontal=10, vertical=4),
            border_radius=6,
            bgcolor="green"
        )
        
        self.file_list = ft.ListView(expand=True, spacing=5)

        self.content = ft.Column(
            controls=[
                ft.Text("BELGE ÜSTVERİLERİ", size=11, color="primary", weight="bold"),
                ft.Card(
                    content=ft.Container(
                        content=ft.Column([
                            ft.Row([self.doc_no, self.urgency_badge], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                            self.date,
                            ft.Divider(height=8),
                            self.subject,
                        ], spacing=4),
                        padding=15,
                    ),
                ),
                ft.Container(height=10),
                ft.Text("PAKET DOSYALARI", size=11, color="primary", weight="bold"),
                self.file_list
            ],
            spacing=8
        )

    def update_data(self, package: EYPPackage):
        self.doc_no.value = package.metadata.document_no or "Tanımsız Belge"
        self.date.value = package.metadata.date or "Tarih bilgisi yok"
        self.subject.value = package.metadata.subject or "Konu girilmemiş"
        
        u = package.metadata.urgency.lower()
        if "acele" in u:
            self.urgency_badge.bgcolor = "red"
            self.urgency_badge.content.value = "ACELE"
        elif "günlü" in u:
            self.urgency_badge.bgcolor = "orange"
            self.urgency_badge.content.value = "GÜNLÜ"
        else:
            self.urgency_badge.bgcolor = "green"
            self.urgency_badge.content.value = "NORMAL"

        self.file_list.controls.clear()
        
        if package.main_document:
            self.file_list.controls.append(
                self._file_item(package.main_document.name, "Resmi Yazı", "description", "primary", package.main_document.path, is_main=True)
            )
        
        for att in package.attachments:
             icon = "insert_drive_file"
             color = "secondary"
             if att.name.lower().endswith(".pdf"):
                 icon = "picture_as_pdf"
                 color = "red"
             elif att.name.lower().endswith((".doc", ".docx", ".udf")):
                 icon = "article"
                 color = "blue"
             
             self.file_list.controls.append(
                  self._file_item(att.name, "Ek Belge", icon, color, att.path)
             )
             
        self.update()

    def _file_item(self, name, type_label, icon, icon_color, path, is_main=False):
        async def handle_click(e):
            await self.on_file_select(path)
            
        return ft.ListTile(
            leading=ft.Icon(icon, color=icon_color),
            title=ft.Text(name, size=13, weight="bold" if is_main else "normal", overflow=ft.TextOverflow.ELLIPSIS),
            subtitle=ft.Text(type_label, size=10),
            on_click=handle_click,
            dense=True,
        )
