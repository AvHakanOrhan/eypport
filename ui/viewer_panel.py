import flet as ft
import os

class ViewerPanel(ft.Container):
    def __init__(self):
        super().__init__()
        self.expand = True
        
        self.title = ft.Text("DOKÜMAN İZLEYİCİ", size=11, color="primary", weight="bold")
        self.viewer = ft.Container(
            content=ft.Column([
                ft.Icon("visibility", size=60, color="outline"),
                ft.Text("Görüntülemek için bir belge seçin", size=14)
            ], alignment=ft.MainAxisAlignment.CENTER, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
            expand=True,
        )

        self.toolbar = ft.Container(
            content=ft.Row(
                controls=[
                    ft.Row([
                        ft.Icon("visibility_outlined", size=16, color="primary"),
                        self.title
                    ], spacing=8),
                    ft.Row([
                        ft.IconButton("zoom_out", icon_size=20),
                        ft.Slider(min=0, max=100, value=50, width=120),
                        ft.IconButton("zoom_in", icon_size=20),
                        ft.VerticalDivider(width=15),
                        ft.IconButton("print", icon_size=20),
                        ft.IconButton("file_download", icon_size=20, icon_color="primary"),
                    ])
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            ),
            padding=ft.padding.symmetric(horizontal=20, vertical=8),
        )

        self.content = ft.Column(
            controls=[
                self.toolbar,
                ft.Divider(height=1),
                self.viewer
            ],
            spacing=0
        )

    def view_file(self, file_path: str):
        if not file_path:
            return

        file_name = file_path.split(os.sep)[-1]
        self.title.value = f"İZLENİYOR: {file_name}"
        
        if file_path.lower().endswith(".pdf"):
            try:
                self.viewer.content = ft.PdfViewer(
                    file_path,
                    expand=True,
                )
            except Exception as e:
                self.viewer.content = ft.Column([
                     ft.Icon("error_outline", size=64, color="error"),
                     ft.Text(f"PDF Yükleme Hatası: {str(e)}")
                ], alignment=ft.MainAxisAlignment.CENTER, horizontal_alignment=ft.CrossAxisAlignment.CENTER)
        else:
            self.viewer.content = ft.Column([
                ft.Icon("insert_drive_file", size=60, color="outline"),
                ft.Text(f"'{file_name}' için önizleme desteklenmiyor.", size=16, weight="bold"),
                ft.Text("Dosyayı harici bir uygulama ile açabilirsiniz.", size=13),
                ft.Container(height=10),
                ft.FilledTonalButton(
                    "Harici Uygulamada Aç", 
                    icon="launch",
                    on_click=lambda _: self._open_external(file_path),
                )
            ], alignment=ft.MainAxisAlignment.CENTER, horizontal_alignment=ft.CrossAxisAlignment.CENTER)
        
        self.update()

    def _open_external(self, path):
        os.startfile(path)
