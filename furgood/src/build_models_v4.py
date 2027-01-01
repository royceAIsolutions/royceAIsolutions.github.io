#!/usr/bin/env python3
"""Adoption v4: ship TF-IDF description text in the browser as a sparse keyword layer.

TF-IDF (unigrams, 400 terms, sublinear tf, L2-normalised) is computed in JavaScript from
exported (idf, coef) pairs — no vocabulary file, no server. Verified by a Python replication
of the JS maths (parity check printed).
Run: ~/.hermes/venvs/furgood/bin/python build_models_v4.py
"""
import json, math, os, re, sys, warnings
warnings.filterwarnings("ignore")
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import roc_auc_score, brier_score_loss
from sklearn.feature_extraction.text import TfidfVectorizer
from scipy.sparse import hstack, csr_matrix

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from build_models_v2 import adoption_frame  # noqa: E402

SKF = StratifiedKFold(5, shuffle=True, random_state=7)
JS_TOK = re.compile(r"\b\w{2,}\b", re.UNICODE)


def js_tfidf(text, vocab):
    """Replicates what the browser will do: lowercase, token regex, sublinear tf * idf, L2 norm."""
    vec = {}
    for m in JS_TOK.finditer((text or "").lower()):
        w = m.group(0)
        j = vocab.get(w)
        if j is not None:
            vec[j] = vec.get(j, 0) + 1
    if not vec:
        return {}
    wts = {j: (1 + math.log(c)) * vocab_idf[j] for j, c in vec.items()}
    norm = math.sqrt(sum(v * v for v in wts.values()))
    return {j: v / norm for j, v in wts.items()} if norm else {}


def main(n_terms=400):
    global vocab_idf
    d, X, y = adoption_frame()
    texts = d["Description"].fillna("").tolist()
    vec = TfidfVectorizer(max_features=n_terms, ngram_range=(1, 1), min_df=10, sublinear_tf=True,
                          token_pattern=r"\b\w{2,}\b")
    T = vec.fit_transform(texts)
    terms = vec.get_feature_names_out()
    vocab = {t: j for j, t in enumerate(terms)}
    vocab_idf = list(vec.idf_)
    print("terms", len(terms), "tfidf dims", T.shape)

    sc = StandardScaler().fit(X.values)
    Xz = sc.transform(X.values)
    Z = hstack([csr_matrix(Xz), T]).tocsr()
    m = LogisticRegression(max_iter=3000, C=0.5)
    p = cross_val_predict(m, Z, y, cv=SKF, method="predict_proba")[:, 1]
    auc = float(roc_auc_score(y, p))
    m.fit(Z, y)
    w = m.coef_[0]
    d_tab, d_txt = w[:X.shape[1]], w[X.shape[1]:]
    b0 = float(m.intercept_[0])
    print(f"tabular + browser-TFIDF CV AUC {auc:.3f} (tabular only 0.644; GBM+text ceiling 0.688)")

    # ---- parity: python replication of the JS maths vs sklearn's own row
    errs = []
    for i in range(30):
        js = js_tfidf(texts[i], vocab)
        z = b0 + float(np.dot((X.values[i] - sc.mean_) / sc.scale_, d_tab))
        z += sum(d_txt[j] * v for j, v in js.items())
        errs.append(abs(1 / (1 + math.exp(-z)) - m.predict_proba(Z[i])[0, 1]))
    print("parity max abs err:", f"{max(errs):.2e}")

    mj = json.load(open(os.path.join(HERE, "models.json")))
    ad = mj["adoption"]
    ad["coef"] = {c: float(d_tab[j]) for j, c in enumerate(X.columns)}
    ad["scaler_mean"] = {c: float(sc.mean_[j]) for j, c in enumerate(X.columns)}
    ad["scaler_scale"] = {c: float(sc.scale_[j]) for j, c in enumerate(X.columns)}
    ad["columns"] = list(X.columns)
    ad["intercept"] = b0
    ad["text_model"] = {"idf": {t: round(float(vec.idf_[j]), 4) for j, t in enumerate(terms)},
                        "coef": {t: round(float(d_txt[j]), 4) for j, t in enumerate(terms)}}
    ad["cv_auc_keywords"] = auc
    ad["cv_auc_tabular_only"] = 0.6437
    ad.setdefault("ablations", {})["text_tfidf_shipped_auc"] = auc
    mj["metrics"]["adoption_text_shipped_auc"] = auc
    json.dump(mj, open(os.path.join(HERE, "models.json"), "w"), indent=1)

    rep = json.load(open(os.path.join(HERE, "models_report.json")))
    rep["adoption_v4"] = {"n_terms": len(terms), "cv_auc_shipped_text": auc, "tabular_only": 0.6437,
                          "brier": float(brier_score_loss(y, p)),
                          "top_pos": sorted([(round(float(d_txt[j]), 3), t) for j, t in enumerate(terms)],
                                            reverse=True)[:10],
                          "top_neg": sorted([(round(float(d_txt[j]), 3), t) for j, t in enumerate(terms)])[:10]}
    json.dump(rep, open(os.path.join(HERE, "models_report.json"), "w"), indent=1)
    print("top pos:", rep["adoption_v4"]["top_pos"][:5])
    print("top neg:", rep["adoption_v4"]["top_neg"][:5])


if __name__ == "__main__":
    main()
