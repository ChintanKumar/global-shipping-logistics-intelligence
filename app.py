"""Streamlit integrated executive product: MySQL+MongoDB+CSV -> PostgreSQL -> ML+Llama."""
import json
from pathlib import Path
import pandas as pd
import plotly.express as px
import streamlit as st
from src.analytics import shipment_dataframe, compute_kpis, make_figures, train_models, fetch_df
from src.ai import (natural_language_sql,run_readonly_query,explain_results,
                    answer_documents,index_rag,executive_insights)
from src.etl import run_etl
from src.config import ROOT

st.set_page_config(page_title='Global Shipping Intelligence',page_icon='🚢',layout='wide')
st.markdown('''<style>
.block-container {max-width:1450px;padding-top:1.3rem}
div[data-testid="stMetric"] {background:rgba(104,134,169,.08);padding:16px;border-radius:12px}
</style>''',unsafe_allow_html=True)
st.title('🚢 Global Shipping & Logistics Intelligence')
st.caption('Enterprise polyglot database capstone • Synthetic demonstration data • Local Ollama')

VIEWS=['Executive Overview','Shipment Explorer','Natural Language SQL','Document Assistant',
       'AI Executive Insights','ETL & Data Quality','Machine Learning']
view=st.sidebar.radio('Navigation',VIEWS,index=0)
st.sidebar.divider()
st.sidebar.caption('Data lineage: MySQL + MongoDB + 2 CSVs → Python ETL → PostgreSQL → AI')
st.sidebar.info('All examples use synthetic data. Generated explanations are decision support only.')

@st.cache_data(ttl=180,show_spinner='Loading warehouse data...')
def dataset():return shipment_dataframe()

@st.cache_data(ttl=60)
def audit_runs():
    return fetch_df('SELECT run_id,started_at,finished_at,status,metrics FROM etl_audit.etl_run ORDER BY run_id DESC LIMIT 15')

@st.cache_data(ttl=60)
def dq_issues():
    return fetch_df('SELECT run_id,source_name,record_key,rule_name,severity,explanation FROM etl_audit.dq_issue ORDER BY issue_id DESC LIMIT 100')

try:
    if view in ['Executive Overview','Shipment Explorer','AI Executive Insights','Machine Learning']:
        df=dataset()
        if df.empty:
            st.warning('No warehouse facts yet. Run the setup scripts and python scripts/run_etl.py.');st.stop()

    if view=='Executive Overview':
        metrics=compute_kpis(df)
        c1,c2,c3,c4=st.columns(4)
        c1.metric('Shipments',f"{metrics['shipment_count']:,}")
        c2.metric('Freight Charges',f"${metrics['total_freight_usd']:,.0f}")
        c3.metric('Delivered On Time',f"{metrics['on_time_rate_delivered']*100:.1f}%" if metrics['on_time_rate_delivered'] is not None else 'N/A')
        c4.metric('Service Tickets',f"{metrics['total_tickets']:,}")
        st.divider()
        for label,fig in make_figures(df).items():
            st.plotly_chart(fig,use_container_width=True)
        st.caption('Metrics come from the PostgreSQL star schema; data is synthetically generated.')

    elif view=='Shipment Explorer':
        st.subheader('Explore consolidated shipment records')
        col1,col2=st.columns(2)
        carrier=col1.selectbox('Carrier',['All']+sorted(df.carrier_name.dropna().unique().tolist()))
        status=col2.selectbox('Shipment status',['All']+sorted(df.status.dropna().unique().tolist()))
        filtered=df.copy()
        if carrier!='All':filtered=filtered[filtered.carrier_name==carrier]
        if status!='All':filtered=filtered[filtered.status==status]
        st.write(f'{len(filtered):,} matching records')
        st.dataframe(filtered.head(500),hide_index=True,use_container_width=True)
        st.download_button('Export filtered CSV',filtered.to_csv(index=False).encode(),file_name='shipping_query_results.csv',mime='text/csv')

    elif view=='Natural Language SQL':
        st.subheader('Ask analytics questions in ordinary language')
        st.caption('Llama generates SELECT, an AST validator restricts relations, and a read-only database role executes with timeout + row limit.')
        question=st.text_input('Question',value='Which carriers have the lowest on-time delivery rate?')
        if st.button('Generate, validate, and execute SQL',type='primary'):
            with st.spinner('Llama is generating SQL on your Mac...'):
                generated=natural_language_sql(question)
            st.session_state['nl_sql']=(question,generated)
        if 'nl_sql' in st.session_state:
            asked,g=st.session_state['nl_sql']
            st.markdown(f"**Validation:** {g['validation_status']}")
            st.code(g['generated_sql'],language='sql')
            if g['validation_status']=='APPROVED':
                try:
                    with st.spinner('Running read-only query...'):
                        result=run_readonly_query(g['validated_sql'],question=asked)
                    st.success(f"Executed safely: {len(result['rows'])} rows returned")
                    st.dataframe(pd.DataFrame(result['rows']),use_container_width=True,hide_index=True)
                    with st.spinner('Generating a factual explanation...'):
                        st.markdown(explain_results(asked,result['sql'],result['rows']))
                except Exception as exc:
                    st.error(f'Query execution blocked or failed: {type(exc).__name__}: {exc}')
            else:st.warning('Unsafe or unsupported SQL was rejected: '+g.get('reason',''))

    elif view=='Document Assistant':
        st.subheader('RAG: Search shipping documents and service tickets')
        st.write('Retrieve from approved shipping policies, MongoDB customs records and customer service tickets.')
        col1,col2=st.columns([1,2])
        if col1.button('Refresh document embeddings'):
            with st.spinner('Embedding approved documents using local Ollama...'):
                st.json(index_rag())
        question=st.text_input('Document question','What should operations do when a shipment is held by customs?')
        if col2.button('Retrieve evidence and answer',type='primary'):
            with st.spinner('Finding relevant source passages...'):
                result=answer_documents(question)
            st.markdown('#### Grounded answer')
            st.write(result['answer'])
            st.markdown('#### Retrieved source evidence')
            for source in result['sources']:
                with st.expander(f"{source['source_system']} · {source['source_id']} · score {source['similarity']:.3f}"):
                    st.write(source['content'])
                    st.json(source['metadata'])

    elif view=='AI Executive Insights':
        st.subheader('Evidence-grounded executive summary')
        kpis=compute_kpis(df)
        path=ROOT/'reports/ml_metrics.json'
        st.json(kpis)
        if st.button('Generate a management briefing',type='primary'):
            if not path.exists():
                st.warning('Run python scripts/run_analytics.py first to generate evaluated ML metrics.')
            else:
                ml=json.loads(path.read_text())
                with st.spinner('Generating business interpretation...'):
                    st.markdown(executive_insights(kpis,ml))
                st.caption('Measured figures are warehouse-derived; any possible causes must remain labeled as hypotheses.')

    elif view=='ETL & Data Quality':
        st.subheader('Pipeline monitoring and data quality')
        if st.button('Run incremental integration now',type='primary'):
            with st.spinner('Extracting MySQL/MongoDB/CSV and reconciling warehouse...'):
                run=run_etl()
            st.success('ETL run finished')
            st.json(run)
            audit_runs.clear();dq_issues.clear();dataset.clear()
        st.markdown('#### Recent runs')
        st.dataframe(audit_runs(),hide_index=True,use_container_width=True)
        st.markdown('#### Recent data-quality issues')
        st.dataframe(dq_issues(),hide_index=True,use_container_width=True)
        st.caption('Run twice without source changes: the second run should report zero new/changed shipment facts.')

    elif view=='Machine Learning':
        st.subheader('Two predictive modeling experiments')
        st.write('1. Late-delivery classifier on delivered records; 2. Freight-cost regression on integrated facts.')
        path=ROOT/'reports/ml_metrics.json'
        if st.button('Train / evaluate both models',type='primary'):
            with st.spinner('Evaluating held-out data...'):
                report=train_models(df,save=True)
            st.json(report)
        elif path.exists():st.json(json.loads(path.read_text()))
        else:st.info('Train both models here or run python scripts/run_analytics.py.')
        st.warning('Training data is synthetic. Reported scores are not verified production accuracy.')

except Exception as exc:
    st.error(f'{type(exc).__name__}: {exc}')
    st.info('Check local services, .env, database initialization and ETL execution steps in README.md.')
