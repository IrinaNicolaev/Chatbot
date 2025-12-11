from typing import List, Dict, Union
import io

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle


def _truncate(text: str, max_len: int) -> str:
    """Truncate text if it exceeds max_len."""
    if len(text) > max_len:
        return text[: max_len - 3] + "..."
    return text


def _calculate_optimal_widths(df: pd.DataFrame, usable_width: float) -> List[float]:
    """
    Calculate optimal column widths based on content, ensuring all columns fit perfectly.
    """
    num_cols = len(df.columns)
    
    # Estimate content length for each column
    col_lengths = []
    for col in df.columns:
        # Check header length
        header_len = len(str(col))
        # Check max content length (sample first 100 rows for performance)
        sample_data = df[col].head(100)
        content_len = max([len(str(v)) for v in sample_data], default=0)
        col_lengths.append(max(header_len, content_len))
    
    # Calculate proportional widths
    total_len = sum(col_lengths)
    if total_len == 0:
        # Equal distribution if no content
        return [usable_width / num_cols] * num_cols
    
    # Distribute width proportionally, with min/max constraints
    min_width = 40  # Minimum column width
    max_width = usable_width * 0.4  # No column takes more than 40% of width
    
    raw_widths = [(length / total_len) * usable_width for length in col_lengths]
    
    # Apply constraints
    widths = []
    for w in raw_widths:
        w = max(min_width, w)  # Apply minimum
        w = min(max_width, w)  # Apply maximum
        widths.append(w)
    
    # Normalize to fit exactly in usable_width
    current_total = sum(widths)
    if current_total > 0:
        scale_factor = usable_width / current_total
        widths = [w * scale_factor for w in widths]
    
    return widths


def _to_paragraph_table(df: pd.DataFrame, max_cell_len: int, base_style: ParagraphStyle) -> List[List[Paragraph]]:
    """
    Convert DataFrame cells to Paragraph objects with text wrapping.
    """
    data_table: List[List[Paragraph]] = []

    # Header style - bold, centered, white text
    header_style = ParagraphStyle(
        "Header", 
        parent=base_style, 
        alignment=1,  # Center
        textColor=colors.white, 
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=11
    )

    # Data cell style - left aligned
    data_style = ParagraphStyle(
        "Cell", 
        parent=base_style, 
        alignment=0,  # Left
        fontName="Helvetica",
        fontSize=8,
        leading=10
    )

    # Add header row
    header_row = [Paragraph(str(col), header_style) for col in df.columns]
    data_table.append(header_row)

    # Add data rows
    for _, row in df.iterrows():
        data_row = [
            Paragraph(_truncate(str(value), max_cell_len), data_style) 
            for value in row.tolist()
        ]
        data_table.append(data_row)

    return data_table


def table_to_pdf_bytes(
    data: Union[pd.DataFrame, List[Dict]],
    max_cell_len: int = 100,
    orientation: str = "landscape",  # "landscape" or "portrait"
    exclude_null_columns: bool = True  # Remove columns with only NULL/empty values
) -> bytes:
    """
    Convert a DataFrame or list of dicts into a perfectly fitted PDF table.
    
    Args:
        data: DataFrame or list of dictionaries
        max_cell_len: Maximum characters per cell before truncation
        orientation: "landscape" (default) or "portrait"
        exclude_null_columns: If True, removes columns that contain only NULL/empty values
    
    Returns:
        PDF file as bytes
    """
    # Convert input to DataFrame
    if isinstance(data, list):
        df = pd.DataFrame(data) if data else pd.DataFrame()
    elif isinstance(data, pd.DataFrame):
        df = data.copy()
    else:
        raise ValueError("data must be a pandas DataFrame or a list of dicts")

    # Remove columns with only NULL values (not False!)
    if exclude_null_columns and not df.empty:
        cols_to_keep = []
        for col in df.columns:
            # Check if column has at least one non-null value
            # Important: False is a valid value, not NULL
            non_null_values = df[col].notna()
            if non_null_values.any():
                # Also check for string representations of null
                col_str = df[col].astype(str)
                has_real_content = (
                    (col_str != 'nan') & 
                    (col_str != 'None') & 
                    (col_str != '') & 
                    (col_str.str.strip() != '')
                ).any()
                
                if has_real_content:
                    cols_to_keep.append(col)
        
        if cols_to_keep:
            df = df[cols_to_keep]

    # Setup PDF document
    buffer = io.BytesIO()
    pagesize = landscape(A4) if orientation == "landscape" else A4
    
    doc = SimpleDocTemplate(
        buffer,
        pagesize=pagesize,
        leftMargin=25,
        rightMargin=25,
        topMargin=30,
        bottomMargin=30,
    )
    
    styles = getSampleStyleSheet()
    base_style = styles["Normal"]
    elements = []

    if df.empty:
        # Handle empty data
        empty_style = ParagraphStyle(
            "Empty",
            parent=base_style,
            fontSize=12,
            alignment=1,
            spaceAfter=20
        )
        elements.append(Paragraph("No data available.", empty_style))
    else:
        # Prepare data
        df = df.fillna("").astype(str)
        
        # Calculate usable width
        page_width, _ = doc.pagesize
        usable_width = page_width - doc.leftMargin - doc.rightMargin
        
        # Convert to paragraph table
        table_data = _to_paragraph_table(df, max_cell_len=max_cell_len, base_style=base_style)
        
        # Calculate optimal column widths
        col_widths = _calculate_optimal_widths(df, usable_width)

        # Create table with styling
        table = Table(table_data, colWidths=col_widths, repeatRows=1)
        table.setStyle(
            TableStyle([
                # Header styling
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2C5282")),
                ("ALIGN", (0, 0), (-1, 0), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                
                # Font sizes
                ("FONTSIZE", (0, 0), (-1, 0), 9),
                ("FONTSIZE", (0, 1), (-1, -1), 8),
                
                # Grid lines
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E0")),
                ("LINEBELOW", (0, 0), (-1, 0), 1.5, colors.HexColor("#2C5282")),
                
                # Alternating row colors
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7FAFC")]),
                
                # Padding
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                
                # Header padding
                ("TOPPADDING", (0, 0), (-1, 0), 8),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
            ])
        )
        elements.append(table)

    # Build PDF
    try:
        doc.build(elements)
    except Exception as exc:
        # Fallback in case of error
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=pagesize)
        error_style = ParagraphStyle("Error", parent=base_style, fontSize=10, textColor=colors.red)
        elements = [
            Paragraph("PDF Generation Error", error_style),
            Paragraph(f"Failed to render table: {str(exc)}", base_style),
        ]
        doc.build(elements)

    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes


# Example usage
if __name__ == "__main__":
    # Test with sample data (including NULL columns and False values)
    sample_data = [
        {"Name": "John Doe", "Email": "john@example.com", "Amount": 1500.50, "Status": "Active", "Notes": None, "Tags": "", "Active": False},
        {"Name": "Jane Smith", "Email": "jane@example.com", "Amount": 2300.75, "Status": "Pending", "Notes": None, "Tags": "", "Active": True},
        {"Name": "Bob Johnson", "Email": "bob@example.com", "Amount": 890.25, "Status": "Active", "Notes": None, "Tags": "", "Active": False},
    ]
    
    # Generate PDF - will exclude 'Notes' and 'Tags' (all NULL/empty) but KEEP 'Active' (has False/True values)
    pdf_bytes = table_to_pdf_bytes(sample_data, orientation="landscape", exclude_null_columns=True)
    
    with open("output_table.pdf", "wb") as f:
        f.write(pdf_bytes)
    
    print("PDF generated successfully!")