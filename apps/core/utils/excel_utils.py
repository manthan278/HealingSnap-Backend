import pandas as pd
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.styles import Font

def generate_excel_file(data: list[dict], file_name: str = "report.xlsx") -> str:

    df = pd.DataFrame(data)

    file_path = f"/tmp/{file_name}"

    df.to_excel(file_path, index=False, engine='openpyxl')

    wb = load_workbook(file_path)
    ws = wb.active

    for col_num, column_cells in enumerate(ws.columns, start=1):
        max_length = 0
        col_letter = get_column_letter(col_num)
        for cell in column_cells:
            try:
                if cell.value:
                    max_length = max(max_length, len(str(cell.value)))
            except Exception as e:
                pass
        adjusted_width = (max_length + 2)
        ws.column_dimensions[col_letter].width = adjusted_width

    # Set header row to bold
    for cell in ws[1]:
        cell.font = Font(bold=True)

    wb.save(file_path)

    return file_path
