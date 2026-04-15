import streamlit as st
import pandas as pd
import requests
import json
import time
import plotly.graph_objects as go
from datetime import datetime
import numpy as np

# Page config
st.set_page_config(page_title="SCADA Alert Monitor", layout="wide", page_icon="⚡")

# Custom CSS for styling
st.markdown("""
<style>
    .stAlert > div {
        padding: 1rem;
        border-radius: 0.5rem;
    }
    .metric-card {
        background-color: #f0f2f6;
        padding: 1rem;
        border-radius: 0.5rem;
        margin: 0.5rem 0;
    }
    div[data-testid="stExpander"] details {
        background-color: #f8f9fa;
        border-radius: 0.5rem;
    }
</style>
""", unsafe_allow_html=True)

# Initialize session state
if 'simulation_running' not in st.session_state:
    st.session_state.simulation_running = False
if 'current_row' not in st.session_state:
    st.session_state.current_row = 0
if 'alert_history' not in st.session_state:
    st.session_state.alert_history = []

# Helper function for safe dictionary navigation
def safe_get(dictionary, *keys, default=None):
    """Safely navigate nested dictionaries"""
    result = dictionary
    for key in keys:
        if isinstance(result, dict):
            result = result.get(key, default)
        else:
            return default
    return result if result is not None else default

# Function to convert to JSON serializable format
def convert_to_json_serializable(obj):
    """Convert pandas/numpy types to JSON serializable types"""
    if isinstance(obj, (pd.Timestamp, datetime)):
        return obj.isoformat()
    elif isinstance(obj, (np.integer, np.int64, np.int32, np.int16, np.int8)):
        return int(obj)
    elif isinstance(obj, (np.floating, np.float64, np.float32, np.float16)):
        return float(obj)
    elif isinstance(obj, np.bool_):
        return bool(obj)
    elif isinstance(obj, np.ndarray):
        return obj.tolist()
    elif pd.isna(obj):
        return None
    return obj

def convert_row_to_json_safe(row_data):
    """Comprehensive conversion of pandas row to JSON-safe dict"""
    cleaned = {}
    for key, value in row_data.items():
        cleaned[key] = convert_to_json_serializable(value)
    return cleaned

# Function to load data
def load_data(uploaded_file):
    """Load Excel or CSV file"""
    try:
        if uploaded_file.name.endswith('.csv'):
            df = pd.read_csv(uploaded_file)
        else:
            df = pd.read_excel(uploaded_file)
        return df
    except Exception as e:
        st.error(f"Error loading file: {str(e)}")
        return None

# Function to parse bounds from text
def parse_bounds(bounds_text):
    """Parse bounds from JSON text input"""
    try:
        bounds_list = json.loads(bounds_text)
        return bounds_list
    except Exception as e:
        st.error(f"Invalid bounds format: {str(e)}")
        return None

# Function to call SCADA endpoint
def send_to_endpoint(row_data, bounds, bearer_token, row_index=0):
    """Send data to SCADA endpoint matching agent's expected format"""
    url = "https://adb-3885123185326048.8.azuredatabricks.net/serving-endpoints/scada_lcl_ucl_alerts_V2/invocations"
    
    headers = {
        "Authorization": f"Bearer {bearer_token}",
        "Content-Type": "application/json"
    }
    
    # Convert to JSON-safe format
    cleaned_row_data = convert_row_to_json_safe(row_data)
    
    # Match agent's expected input format
    payload = {
        "dataframe_records": [{
            "row": cleaned_row_data,
            "bounds": bounds,
            "meta": {
                "source": "streamlit",
                "row_index": row_index,
                "timestamp": datetime.now().isoformat()
            }
        }]
    }
    
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=30)
        response.raise_for_status()
        return response.json(), None
    except requests.exceptions.RequestException as e:
        return None, f"Request error: {str(e)}"
    except json.JSONDecodeError as e:
        return None, f"JSON decode error: {str(e)}"

# Function to get severity color based on agent's severity levels
def get_severity_color(severity):
    """Return color based on severity (INFO, LOW, MEDIUM, HIGH, CRITICAL)"""
    colors = {
        "CRITICAL": "#8b0000",   # Dark Red
        "HIGH": "#dc3545",       # Red
        "MEDIUM": "#fd7e14",     # Orange
        "LOW": "#ffc107",        # Yellow
        "INFO": "#28a745",       # Green
        "NORMAL": "#28a745"      # Green
    }
    return colors.get(severity.upper(), "#6c757d")

def get_severity_emoji(severity):
    """Return emoji based on severity"""
    emojis = {
        "CRITICAL": "🔴",
        "HIGH": "🚨",
        "MEDIUM": "🟠",
        "LOW": "🟡",
        "INFO": "🟢",
        "NORMAL": "✅"
    }
    return emojis.get(severity.upper(), "ℹ️")

# Function to create gauge chart
def create_gauge_chart(value, lcl, ucl, parameter_name):
    """Create a gauge chart for parameter"""
    
    # Determine color based on value
    if value < lcl:
        color = "#dc3545"  # Red
        status = "Below LCL"
    elif value > ucl:
        color = "#fd7e14"  # Orange
        status = "Above UCL"
    else:
        color = "#28a745"  # Green
        status = "Normal"
    
    # Calculate range for gauge
    max_range = max(ucl * 1.2, value * 1.2) if ucl > 0 else 100
    
    fig = go.Figure(go.Indicator(
        mode="gauge+number+delta",
        value=value,
        domain={'x': [0, 1], 'y': [0, 1]},
        title={'text': f"{parameter_name}<br><sub>{status}</sub>", 'font': {'size': 12}},
        delta={'reference': (lcl + ucl) / 2, 'increasing': {'color': color}},
        gauge={
            'axis': {'range': [None, max_range], 'tickwidth': 1},
            'bar': {'color': color, 'thickness': 0.75},
            'bgcolor': "white",
            'borderwidth': 2,
            'bordercolor': "gray",
            'steps': [
                {'range': [0, lcl], 'color': '#ffebee'},
                {'range': [lcl, ucl], 'color': '#e8f5e9'},
                {'range': [ucl, max_range], 'color': '#fff3e0'}
            ],
            'threshold': {
                'line': {'color': "red", 'width': 4},
                'thickness': 0.75,
                'value': ucl
            }
        }
    ))
    
    fig.update_layout(
        height=250,
        margin=dict(l=20, r=20, t=50, b=20),
        font={'size': 10}
    )
    
    return fig

# Function to create deviation bar chart
def create_deviation_chart(deviation_details):
    """Create horizontal bar chart for deviations with error handling"""
    
    if not deviation_details:
        fig = go.Figure()
        fig.add_annotation(
            text="No deviation data available",
            xref="paper", yref="paper",
            x=0.5, y=0.5, showarrow=False,
            font=dict(size=16)
        )
        fig.update_layout(height=400)
        return fig
    
    params = []
    values = []
    colors_list = []
    hover_texts = []
    
    for param, details in deviation_details.items():
        params.append(param)
        value = details.get('value', 0)
        values.append(value)
        
        lcl = details.get('LCL', 0)
        ucl = details.get('UCL', 0)
        below_lcl = details.get('below_LCL', False)
        above_ucl = details.get('above_UCL', False)
        
        if below_lcl:
            colors_list.append('#dc3545')  # Red
            status = "Below LCL"
        elif above_ucl:
            colors_list.append('#fd7e14')  # Orange
            status = "Above UCL"
        else:
            colors_list.append('#28a745')  # Green
            status = "Normal"
        
        hover_texts.append(
            f"{param}<br>Value: {value:.2f}<br>LCL: {lcl:.2f}<br>UCL: {ucl:.2f}<br>Status: {status}"
        )
    
    fig = go.Figure(data=[
        go.Bar(
            x=values,
            y=params,
            orientation='h',
            marker=dict(color=colors_list),
            text=[f"{v:.2f}" for v in values],
            textposition='auto',
            hovertext=hover_texts,
            hoverinfo='text'
        )
    ])
    
    fig.update_layout(
        title="Parameter Values Overview",
        xaxis_title="Value",
        yaxis_title="Parameter",
        height=400,
        showlegend=False,
        margin=dict(l=150, r=20, t=40, b=40)
    )
    
    return fig

# Function to create time series chart for alert history
def create_alert_timeline(alert_history):
    """Create timeline of alerts"""
    if not alert_history:
        return None
    
    df = pd.DataFrame(alert_history)
    
    severity_order = {"CRITICAL": 5, "HIGH": 4, "MEDIUM": 3, "LOW": 2, "INFO": 1}
    df['severity_num'] = df['severity'].map(severity_order)
    
    fig = go.Figure()
    
    for severity in ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]:
        severity_data = df[df['severity'] == severity]
        if not severity_data.empty:
            fig.add_trace(go.Scatter(
                x=severity_data['row_index'],
                y=severity_data['severity_num'],
                mode='markers',
                name=severity,
                marker=dict(
                    size=12,
                    color=get_severity_color(severity),
                    line=dict(width=2, color='white')
                ),
                text=severity_data['description'],
                hovertemplate='<b>Row %{x}</b><br>%{text}<extra></extra>'
            ))
    
    fig.update_layout(
        title="Alert Timeline",
        xaxis_title="Row Index",
        yaxis_title="Severity",
        yaxis=dict(
            tickmode='array',
            tickvals=[1, 2, 3, 4, 5],
            ticktext=['INFO', 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL']
        ),
        height=300,
        showlegend=True,
        hovermode='closest'
    )
    
    return fig

# Function to visualize alerts
def visualize_alerts(response_data, row_index):
    """Visualize alert data in dashboard with robust error handling"""
    
    if not response_data or 'predictions' not in response_data:
        st.error("❌ Invalid response data")
        with st.expander("🔍 View Response", expanded=False):
            st.json(response_data if response_data else {"error": "No response data"})
        return
    
    prediction = response_data['predictions'][0]
    
    # Safely extract data with defaults
    llm_analysis = prediction.get('llm_analysis', {})
    deviation = prediction.get('deviation', {})
    deviation_details = deviation.get('details', {})
    has_deviation = prediction.get('has_deviation', False)
    error = prediction.get('error')
    
    # Show error if exists
    if error:
        st.error(f"⚠️ Error in prediction: {error}")
    
    # Header
    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    st.markdown(f"### 📊 Row {row_index + 1} - Alert Analysis")
    st.markdown(f"**Timestamp:** {timestamp}")
    
    # Severity Alert
    severity = llm_analysis.get('severity', 'INFO' if not has_deviation else 'UNKNOWN')
    severity_color = get_severity_color(severity)
    severity_emoji = get_severity_emoji(severity)
    
    col1, col2, col3 = st.columns([1, 2, 1])
    
    with col1:
        st.markdown(f"""
        <div style='background-color: {severity_color}; color: white; padding: 20px; 
        border-radius: 10px; text-align: center;'>
            <h1 style='margin: 0;'>{severity_emoji}</h1>
            <h2 style='margin: 10px 0 0 0;'>{severity}</h2>
            <p style='margin: 5px 0 0 0; font-size: 12px;'>Severity Level</p>
        </div>
        """, unsafe_allow_html=True)
    
    with col2:
        description = llm_analysis.get('description', 'No description available')
        st.markdown(f"""
        <div style='background-color: #f8f9fa; padding: 20px; border-radius: 10px; 
        border-left: 5px solid {severity_color};'>
            <p style='margin: 0; font-size: 14px;'><strong>Description:</strong></p>
            <p style='margin: 5px 0;'>{description}</p>
        </div>
        """, unsafe_allow_html=True)
    
    with col3:
        is_alert = llm_analysis.get('is_alert', has_deviation)
        alert_icon = "🚨" if is_alert else "✅"
        alert_text = "ALERT ACTIVE" if is_alert else "NORMAL"
        alert_bg = "#dc3545" if is_alert else "#28a745"
        
        st.markdown(f"""
        <div style='background-color: {alert_bg}; color: white; 
        padding: 20px; border-radius: 10px; text-align: center;'>
            <h2 style='margin: 0;'>{alert_icon}</h2>
            <p style='margin: 5px 0 0 0;'>{alert_text}</p>
        </div>
        """, unsafe_allow_html=True)
    
    st.markdown("---")
    
    # Check if deviation_details exists
    if not deviation_details:
        if has_deviation:
            st.warning("⚠️ Deviation detected but no details available")
        else:
            st.success("✅ No deviations detected - All parameters within normal range")
        with st.expander("🔍 View Full Response", expanded=False):
            st.json(response_data)
        return
    
    # Store alert in history
    if is_alert:
        st.session_state.alert_history.append({
            'row_index': row_index,
            'timestamp': timestamp,
            'severity': severity,
            'description': description,
            'parameters': list(deviation_details.keys())
        })
    
    # Gauge Charts
    st.markdown("#### 📈 Real-time Parameter Monitoring")
    
    # Create gauge charts in rows of 4
    params_list = list(deviation_details.items())
    num_params = len(params_list)
    cols_per_row = 4
    
    for i in range(0, num_params, cols_per_row):
        cols = st.columns(cols_per_row)
        for j, (param, details) in enumerate(params_list[i:i+cols_per_row]):
            with cols[j]:
                fig = create_gauge_chart(
                    details.get('value', 0),
                    details.get('LCL', 0),
                    details.get('UCL', 0),
                    param
                )
                st.plotly_chart(fig, use_container_width=True, key=f"gauge_{row_index}_{param}")
    
    # Deviation Table
    st.markdown("#### 📋 Deviation Details")
    
    table_data = []
    for param, details in deviation_details.items():
        below_lcl = details.get('below_LCL', False)
        above_ucl = details.get('above_UCL', False)
        
        if below_lcl:
            status = "🔴 Below LCL"
            status_text = "CRITICAL"
        elif above_ucl:
            status = "🟠 Above UCL"
            status_text = "WARNING"
        else:
            status = "🟢 Normal"
            status_text = "NORMAL"
        
        table_data.append({
            "Parameter": param,
            "Value": f"{details.get('value', 0):.3f}",
            "LCL": f"{details.get('LCL', 0):.3f}",
            "UCL": f"{details.get('UCL', 0):.3f}",
            "Status": status,
            "Classification": status_text
        })
    
    df_table = pd.DataFrame(table_data)
    st.dataframe(df_table, use_container_width=True, hide_index=True)
    
    # Bar Chart
    st.markdown("#### 📊 Parameter Deviation Overview")
    fig_bar = create_deviation_chart(deviation_details)
    st.plotly_chart(fig_bar, use_container_width=True, key=f"bar_{row_index}")
    
    # LLM Analysis Section
    st.markdown("#### 🤖 AI Analysis & Recommendations")
    
    col_left, col_right = st.columns(2)
    
    with col_left:
        # Recommendations
        recommendations = llm_analysis.get('recommendations')
        if recommendations:
            st.info(f"**💡 Recommendations:**\n\n{recommendations}")
        else:
            st.warning("⚠️ No recommendations available")
    
    with col_right:
        # Primary Parameters
        primary_params = llm_analysis.get('primary_parameters', [])
        if primary_params:
            st.markdown("**🎯 Primary Parameters of Concern:**")
            for param in primary_params:
                st.markdown(f"- `{param}`")
        else:
            st.info("No primary parameters identified")
    
    # Show raw response in expander for debugging
    with st.expander("🔍 Raw API Response", expanded=False):
        st.json(prediction)
    
    st.markdown("---")

# Main App
def main():
    st.title("⚡ SCADA Alert Simulation Dashboard")
    st.markdown("Real-time monitoring and alert simulation for Centrifugal Casting Machine SCADA parameters")
    
    # Sidebar Configuration
    with st.sidebar:
        st.header("⚙️ Configuration")
        
        # Bearer Token
        bearer_token = st.text_input(
            "Bearer Token",
            type="password",
            help="Enter your Databricks API bearer token"
        )
        
        # Simulation Speed
        speed_options = {
            "1 second": 1,
            "2 seconds": 2,
            "5 seconds": 5,
            "10 seconds": 10,
            "15 seconds": 15,
            "20 seconds": 20,
            "25 seconds": 25,
            "30 seconds": 30
        }
        
        simulation_speed = st.selectbox(
            "Simulation Interval",
            options=list(speed_options.keys()),
            index=2,
            help="Time interval between each row simulation"
        )
        
        interval = speed_options[simulation_speed]
        
        st.markdown("---")
        
        # Bounds Configuration
        st.subheader("📏 Control Limits (Bounds)")
        st.caption("Define LCL and UCL for each parameter")
        
        default_bounds = [
            {"parameter": "bogie_speed1", "LCL": 469.999, "UCL": 480},
            {"parameter": "bogie_speed2", "LCL": 460, "UCL": 470},
            {"parameter": "bogie_speed3", "LCL": 430, "UCL": 440},
            {"parameter": "bogie_speed4", "LCL": 419.86, "UCL": 420.14},
            {"parameter": "hopper_speed1", "LCL": 730, "UCL": 800},
            {"parameter": "hopper_speed2", "LCL": 640, "UCL": 703},
            {"parameter": "hopper_speed3", "LCL": 139.999, "UCL": 160}
        ]
        
        bounds_text = st.text_area(
            "Bounds (JSON format)",
            value=json.dumps(default_bounds, indent=2),
            height=300,
            help="Define LCL and UCL for each parameter in JSON format"
        )
        
        st.markdown("---")
        
        # Statistics
        if st.session_state.alert_history:
            st.subheader("📊 Alert Statistics")
            severity_counts = {}
            for alert in st.session_state.alert_history:
                sev = alert['severity']
                severity_counts[sev] = severity_counts.get(sev, 0) + 1
            
            for severity, count in sorted(severity_counts.items(), 
                                        key=lambda x: {"CRITICAL": 5, "HIGH": 4, "MEDIUM": 3, "LOW": 2, "INFO": 1}.get(x[0], 0), 
                                        reverse=True):
                st.metric(f"{get_severity_emoji(severity)} {severity}", count)
    
    # Main Content
    uploaded_file = st.file_uploader(
        "📁 Upload SCADA Data (Excel or CSV)",
        type=['xlsx', 'xls', 'csv'],
        help="Upload file containing SCADA parameter data"
    )
    
    if uploaded_file is not None:
        df = load_data(uploaded_file)
        
        if df is not None:
            st.success(f"✅ Loaded {len(df)} rows of data")
            
            # Show data preview
            with st.expander("📊 Data Preview & Info", expanded=False):
                st.dataframe(df.head(10), use_container_width=True)
                
                col1, col2 = st.columns(2)
                with col1:
                    st.markdown("**Columns:**")
                    st.write(", ".join(df.columns.tolist()))
                
                with col2:
                    st.markdown("**Shape:**")
                    st.write(f"Rows: {len(df)}, Columns: {len(df.columns)}")
                
                with st.expander("Data Types", expanded=False):
                    st.write(df.dtypes)
            
            # Parse bounds
            bounds = parse_bounds(bounds_text)
            
            if bounds and bearer_token:
                # Control Buttons
                col1, col2, col3, col4 = st.columns([1, 1, 1, 1])
                
                with col1:
                    start_btn = st.button("▶️ Start Simulation", use_container_width=True, type="primary")
                
                with col2:
                    stop_btn = st.button("⏸️ Stop", use_container_width=True)
                
                with col3:
                    reset_btn = st.button("🔄 Reset", use_container_width=True)
                
                with col4:
                    clear_history_btn = st.button("🗑️ Clear History", use_container_width=True)
                
                if start_btn:
                    st.session_state.simulation_running = True
                
                if stop_btn:
                    st.session_state.simulation_running = False
                
                if reset_btn:
                    st.session_state.simulation_running = False
                    st.session_state.current_row = 0
                    st.rerun()
                
                if clear_history_btn:
                    st.session_state.alert_history = []
                    st.rerun()
                
                # Show alert timeline if history exists
                if st.session_state.alert_history:
                    st.markdown("### 📈 Alert History Timeline")
                    timeline_fig = create_alert_timeline(st.session_state.alert_history)
                    if timeline_fig:
                        st.plotly_chart(timeline_fig, use_container_width=True)
                
                # Simulation
                if st.session_state.simulation_running:
                    progress_bar = st.progress(0)
                    status_text = st.empty()
                    alert_container = st.container()
                    
                    total_rows = len(df)
                    
                    for idx in range(st.session_state.current_row, total_rows):
                        if not st.session_state.simulation_running:
                            break
                        
                        status_text.info(f"🔄 Processing Row {idx + 1} of {total_rows}")
                        progress_bar.progress((idx + 1) / total_rows)
                        
                        row_data = df.iloc[idx].to_dict()
                        
                        response_data, error = send_to_endpoint(
                            row_data, bounds, bearer_token, idx
                        )
                        
                        if error:
                            st.error(f"❌ Error: {error}")
                            st.session_state.simulation_running = False
                            break
                        
                        with alert_container:
                            visualize_alerts(response_data, idx)
                        
                        st.session_state.current_row = idx + 1
                        
                        if idx < total_rows - 1:
                            time.sleep(interval)
                    
                    if st.session_state.current_row >= total_rows:
                        st.success("✅ Simulation completed!")
                        st.balloons()
                        st.session_state.simulation_running = False
                        st.session_state.current_row = 0
            
            elif not bearer_token:
                st.warning("⚠️ Please enter Bearer Token in the sidebar")
            elif not bounds:
                st.warning("⚠️ Please provide valid Bounds configuration")
    
    else:
        # Show instructions
        st.info("""
        ### 📝 Getting Started
        
        1. **Upload SCADA Data**: Upload your Excel or CSV file containing SCADA parameters
        2. **Configure Token**: Enter your Databricks API bearer token in the sidebar
        3. **Set Bounds**: Configure control limits (LCL/UCL) for each parameter
        4. **Start Simulation**: Click "Start Simulation" to begin processing rows
        
        ### 📊 Features
        
        - **Real-time Monitoring**: Visual gauges showing parameter status
        - **AI-Powered Analysis**: LLM-based severity assessment and recommendations
        - **Alert Timeline**: Track alert history across simulation
        - **Deviation Detection**: Automatic detection of values outside control limits
        """)

if __name__ == "__main__":
    main()