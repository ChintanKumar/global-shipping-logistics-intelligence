"""Warehouse-backed KPIs, three visualizations and two evaluated ML models."""
import json
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
import psycopg2
import plotly.express as px
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import accuracy_score, f1_score, mean_absolute_error, r2_score, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from .config import Config, ROOT

FEATURES_NUM=['planned_transit_days','distance_nm','weight_kg','origin_congestion_index',
              'origin_wait_hours','bunker_fuel_usd_per_ton','ship_month']
FEATURES_CAT=['cargo_category','carrier_name','origin_region']
FEATURES=FEATURES_NUM+FEATURES_CAT


def fetch_df(sql,params=None,cfg=None):
    cfg=cfg or Config()
    conn=psycopg2.connect(cfg.pg_dsn)
    try:
        with conn.cursor() as cur:
            cur.execute(sql,params or ())
            names=[c.name for c in cur.description]
            return pd.DataFrame(cur.fetchall(),columns=names)
    finally:conn.close()


def shipment_dataframe(cfg=None):
    """Data for EDA & ML comes ONLY from integrated PostgreSQL warehouse."""
    return fetch_df('''SELECT f.shipment_code,f.status,f.is_delayed,f.delay_days,
            f.total_charges_usd,f.weight_kg,f.origin_congestion_index,
            f.origin_wait_hours,f.bunker_fuel_usd_per_ton,f.ticket_count,
            f.customs_held_days,f.cargo_category,r.distance_nm,r.planned_transit_days,
            c.carrier_name,p.region AS origin_region,d.month AS ship_month,
            d.year AS ship_year,d.month_label
        FROM dw.fact_shipment f JOIN dw.dim_route r ON r.route_key=f.route_key
        JOIN dw.dim_carrier c ON c.carrier_key=f.carrier_key
        JOIN dw.dim_port p ON p.port_key=r.origin_port_key
        JOIN dw.dim_date d ON d.date_key=f.ship_date_key''',cfg=cfg)


def compute_kpis(df):
    if df.empty:
        return {'shipment_count':0,'total_freight_usd':0,'avg_freight_usd':0,
                'on_time_rate_delivered':None,'avg_delay_days_delivered':None,'total_tickets':0}
    delivered=df[df['status']=='DELIVERED']
    cost=pd.to_numeric(df['total_charges_usd'],errors='coerce')
    return {'shipment_count':len(df),'total_freight_usd':round(float(cost.sum()),2),
            'avg_freight_usd':round(float(cost.mean()),2),
            'on_time_rate_delivered':round(float((~delivered['is_delayed'].astype(bool)).mean()),3)
                if not delivered.empty else None,
            'avg_delay_days_delivered':round(float(pd.to_numeric(delivered['delay_days']).mean()),2)
                if not delivered.empty else None,
            'total_tickets':int(pd.to_numeric(df['ticket_count'],errors='coerce').fillna(0).sum())}


def make_figures(df):
    """Actual interactive Plotly figures, not static illustrations."""
    if df.empty:return {}
    df=df.copy()
    for col in ('total_charges_usd','delay_days','origin_congestion_index'):
        df[col]=pd.to_numeric(df[col],errors='coerce')
    monthly=df.groupby(['ship_year','ship_month'],as_index=False).agg(
        shipment_count=('shipment_code','size'),total_freight_usd=('total_charges_usd','sum'))
    monthly['period']=monthly['ship_year'].astype(str)+'-'+monthly['ship_month'].astype(str).str.zfill(2)
    fig1=px.line(monthly,x='period',y='shipment_count',markers=True,
                 title='Monthly Shipment Volume',labels={'shipment_count':'Shipments','period':'Month'})
    carriers=df[df['status']=='DELIVERED'].groupby('carrier_name',as_index=False).agg(
        mean_delay=('delay_days','mean'),shipments=('shipment_code','size'))
    top=carriers.sort_values('mean_delay',ascending=False).head(12)
    fig2=px.bar(top,x='carrier_name',y='mean_delay',title='Average Delivery Delay by Carrier',
                labels={'carrier_name':'Carrier','mean_delay':'Delay (days)'})
    fig3=px.scatter(df,x='origin_congestion_index',y='total_charges_usd',
                    color='cargo_category',opacity=.48,
                    hover_data=['shipment_code','carrier_name'],
                    title='Freight Cost vs. Origin Port Congestion',
                    labels={'origin_congestion_index':'Congestion Index','total_charges_usd':'Total Freight (USD)'})
    return {'monthly_volume':fig1,'carrier_delays':fig2,'cost_vs_congestion':fig3}


def _pipeline(kind='classification'):
    preprocessor=ColumnTransformer([
       ('numeric',Pipeline([('imputer',SimpleImputer(strategy='median'))]),FEATURES_NUM),
       ('categorical',Pipeline([('imputer',SimpleImputer(strategy='most_frequent')),
         ('onehot',OneHotEncoder(handle_unknown='ignore'))]),FEATURES_CAT)])
    estimator=(RandomForestClassifier(n_estimators=90,max_depth=12,min_samples_leaf=5,
                                      class_weight='balanced_subsample',random_state=42,n_jobs=-1)
               if kind=='classification' else
               RandomForestRegressor(n_estimators=90,max_depth=16,min_samples_leaf=3,
                                     random_state=42,n_jobs=-1))
    return Pipeline([('prep',preprocessor),('model',estimator)])


def train_models(df=None,cfg=None,save=True):
    """Delay classification and freight price regression on warehouse facts.

    Split is reproducible; excludes delivered_date, delay_days and customs_hold_days
    as predictors to avoid using post-delivery outcomes to predict at departure.
    Random splits can still overestimate real-world generalization on synthetic data.
    """
    if df is None:df=shipment_dataframe(cfg)
    if len(df)<100:raise ValueError('Need at least 100 warehouse shipments for reliable classroom ML experiment')
    frame=df.copy()
    for col in FEATURES_NUM+['total_charges_usd']:
        frame[col]=pd.to_numeric(frame[col],errors='coerce')
    frame=frame.dropna(subset=['total_charges_usd'])
    delivered=frame[frame['status']=='DELIVERED'].copy()
    if len(delivered)<100:raise ValueError('Not enough delivered shipments for classification')
    X=delivered[FEATURES]; y=delivered['is_delayed'].astype(int)
    X_train,X_test,y_train,y_test=train_test_split(X,y,test_size=.25,random_state=42,stratify=y)
    classification=_pipeline('classification')
    classification.fit(X_train,y_train)
    predicted=classification.predict(X_test)
    proba=classification.predict_proba(X_test)[:,1] if len(classification.classes_)>1 else np.full(len(predicted),float(y_train.mean()))
    clf_metrics={'rows':len(delivered),'train_rows':len(X_train),'test_rows':len(X_test),
        'accuracy':round(float(accuracy_score(y_test,predicted)),4),
        'f1':round(float(f1_score(y_test,predicted,zero_division=0)),4),
        'roc_auc':round(float(roc_auc_score(y_test,proba)),4) if y_test.nunique()>1 else None,
        'baseline_majority_accuracy':round(float(max(y_test.mean(),1-y_test.mean())),4)}
    X2=frame[FEATURES];y2=frame['total_charges_usd'].astype(float)
    Xt,Xv,yt,yv=train_test_split(X2,y2,test_size=.25,random_state=42)
    regression=_pipeline('regression')
    regression.fit(Xt,yt)
    pred2=regression.predict(Xv)
    reg_metrics={'rows':len(frame),'test_rows':len(Xv),
        'mae_usd':round(float(mean_absolute_error(yv,pred2)),2),
        'r2':round(float(r2_score(yv,pred2)),4),
        'baseline_mean_mae_usd':round(float(mean_absolute_error(yv,np.repeat(float(yt.mean()),len(yv)))),2)}
    result={'delay_classification':clf_metrics,'freight_cost_regression':reg_metrics,
            'interpretation':('These models were trained on synthetic data. Metrics evaluate the held-out '
                'synthetic sample only, not real-world shipping outcomes. Predictions are decision-support '
                'signals, not guaranteed forecasts. No post-delivery outcome is used as an input feature.')}
    if save:
        folder=ROOT/'reports';folder.mkdir(exist_ok=True)
        (folder/'ml_metrics.json').write_text(json.dumps(result,indent=2))
        joblib.dump(classification,folder/'delay_classifier.joblib')
        joblib.dump(regression,folder/'freight_regressor.joblib')
    return result


def export_analytics():
    df=shipment_dataframe()
    out=ROOT/'reports';out.mkdir(exist_ok=True)
    kpis=compute_kpis(df)
    (out/'kpis.json').write_text(json.dumps(kpis,indent=2))
    for name,fig in make_figures(df).items():fig.write_html(out/(name+'.html'),include_plotlyjs='cdn')
    metrics=train_models(df)
    print(json.dumps({'kpis':kpis,'ml':metrics},indent=2))
    return kpis,metrics
