# Payment Platform Analytics Dashboard

A comprehensive Streamlit-based analytics dashboard for payment platform data analysis.

## Features

- **Merchant Analytics**: Track active/inactive merchants and their transaction volumes
- **Customer Insights**: Monitor customer acquisition, retention, and marketing opt-in rates
- **Volume Analysis**: 60-day transaction volume breakdowns with daily, weekly, and monthly averages
- **Forecasting**: Naive forecasting for next 2 months and same period next year
- **Top Performers**: Identify top merchants by value and growth potential
- **Custom Projections**: Flexible time window projections (7-90 days)
- **Data Export**: Download processed analytics as CSV files

## Data Requirements

The application expects a ZIP file containing:
- **Customer List**: Excel file (e.g., `customer_list-*.xlsx`) with merchant information
- **Customer Data**: CSV files (e.g., `Customers-*.csv`) with customer transaction data

### Expected Data Format

**Customer CSV columns:**
- Customer ID
- Customer Since (datetime with timezone support)
- Marketing Allowed (boolean)
- Other customer details

**Merchant Excel columns:**
- Legal Business Name
- DBA Name
- Account Status
- MTD Volume
- Last Month Volume

## Installation

1. Clone the repository:
```bash
git clone https://github.com/kritinkaul/finaldemoSS.git
cd finaldemoSS
```

2. Create a virtual environment:
```bash
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
```

3. Install dependencies:
```bash
pip install streamlit pandas numpy openpyxl
```

## Usage

1. Start the Streamlit application:
```bash
streamlit run streamlit_app.py
```

2. Open your browser to `http://localhost:8501`

3. Upload your data ZIP file using the sidebar

4. Configure settings:
   - Choose active customer window anchor (today vs max dataset date)
   - Adjust custom projection window (7-90 days)

5. View analytics and download results

## Key Metrics

- **Active Merchant**: MTD Volume > 0 OR Last Month Volume > 0
- **Active Customer**: Customer Since within last 30 days
- **60-day Proxy**: MTD Volume + Last Month Volume
- **Momentum**: MTD Volume - Last Month Volume

## Technology Stack

- **Frontend**: Streamlit
- **Data Processing**: Pandas, NumPy
- **File Handling**: openpyxl for Excel files
- **Language**: Python 3.12+

## License

This project is for demonstration purposes.
