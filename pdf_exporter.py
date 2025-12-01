# pdf_exporter.py
from typing import List, Dict, Union
import io

import pandas as pd
from reportlab.lib.pagesizes import letter, landscape
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet


def table_to_pdf_bytes(
    data: Union[pd.DataFrame, List[Dict]]
) -> bytes:
    """
    Convertește un DataFrame (sau listă de dict-uri) într-un PDF (bytes).
    - data: pd.DataFrame sau listă de dict-uri cu chei = nume coloane
    Returnează: bytes care reprezintă conținutul PDF-ului.
    """

    # Asigurăm că avem un DataFrame
    if isinstance(data, list):
        if data:
            df = pd.DataFrame(data)
        else:
            df = pd.DataFrame()
    elif isinstance(data, pd.DataFrame):
        df = data.copy()
    else:
        raise ValueError("data must be a pandas DataFrame or a list of dicts")

    buffer = io.BytesIO()

    # Folosim landscape ca să încapă mai multe coloane
    doc = SimpleDocTemplate(buffer, pagesize=landscape(letter))
    elements = []

    styles = getSampleStyleSheet()
    title = Paragraph("Query Results", styles["Heading1"])
    elements.append(title)

    if df.empty:
        elements.append(Paragraph("No data returned.", styles["Normal"]))
    else:
        # Convertim DF în listă de liste: header + rows
        data_table = [df.columns.tolist()] + df.astype(str).values.tolist()

        table = Table(data_table, repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.gray),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 0), (-1, 0), 10),
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.black),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.whitesmoke, colors.lightgrey]),
                ]
            )
        )

        elements.append(table)

    doc.build(elements)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes
