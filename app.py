import os
import json
import math
import time
from urllib.parse import urlencode

import requests
from flask import Flask, request, Response, render_template_string

# -----------------------------
# Config
# -----------------------------
MICROBURBS_AUTH = os.getenv("MICROBURBS_TOKEN", "test")  # sandbox token
APP_HOST = os.getenv("HOST", "127.0.0.1")
APP_PORT = int(os.getenv("PORT", "8000"))
APP_DEBUG = os.getenv("DEBUG", "1") == "1"

# -----------------------------
# Cache (simple in-memory TTL)
# -----------------------------
CACHE = {}
TTL_SECONDS = 120

def cache_get(key):
    obj = CACHE.get(key)
    if not obj:
        return None
    if time.time() - obj["t"] > TTL_SECONDS:
        CACHE.pop(key, None)
        return None
    return obj["data"]

def cache_set(key, data):
    CACHE[key] = {"t": time.time(), "data": data}

# -----------------------------
# Sanitise JSON (no NaN/Inf)
# -----------------------------
def sanitize(obj):
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    if isinstance(obj, dict):
        return {k: sanitize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [sanitize(v) for v in obj]
    if isinstance(obj, str) and obj.strip().lower() in {"", "nan", "none", "null"}:
        return None
    return obj

def json_response(data, status=200):
    clean = sanitize(data)
    return Response(json.dumps(clean, separators=(",", ":"), allow_nan=False),
                    mimetype="application/json", status=status)

# -----------------------------
# Flask
# -----------------------------
app = Flask(__name__)

INDEX_HTML = r"""
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>Microburbs Explorer (Sandbox)</title>
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"
    integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=" crossorigin="" />
  <style>
    :root{--bg:#0a0a0a;--card:#111;--ink:#f2f2f2;--muted:#b7b7b7;--acc:#7dd3fc;--outline:#3b82f6;--brand:#22d3ee}
    html,body{margin:0;font-family:Inter,system-ui,-apple-system,Segoe UI,Roboto,Arial;background:var(--bg);color:var(--ink)}
    .wrap{max-width:1240px;margin:0 auto;padding:18px}
    h1{font-size:1.35rem;margin:0 0 12px}
    .toolbar{display:grid;grid-template-columns:1fr auto auto auto;gap:10px;align-items:center}
    .toolbar2{margin-top:10px;display:grid;grid-template-columns:1fr 1fr auto;gap:10px;align-items:center}
    input[type="text"],select,button{padding:10px 12px;border-radius:10px;border:1px solid #2a2a2a;background:#121212;color:var(--ink)}
    button{cursor:pointer}
    button.primary{background:#0b3b4b;border-color:#124e63}
    .grid{display:grid;grid-template-columns:1fr 380px;gap:14px;margin-top:14px}
    #map{height:560px;border-radius:12px;overflow:hidden}
    .cards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
    .card{background:var(--card);border:1px solid #1f1f1f;border-radius:14px;padding:12px;display:flex;flex-direction:column;gap:8px;cursor:pointer;transition:box-shadow .15s,border-color .15s}
    .card:hover{border-color:#2a2a2a}
    .card.selected{border-color:var(--outline);box-shadow:0 0 0 2px rgba(59,130,246,.35)}
    .title{font-weight:700}
    .pill{display:inline-block;padding:2px 8px;border-radius:999px;font-size:12px;border:1px solid #2a2a2a;color:var(--muted)}
    .muted{color:var(--muted);font-size:13px}
    .row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
    .empty{color:#aaa;padding:10px 0}
    .foot{margin-top:8px;color:var(--muted);font-size:12px}
    a{color:var(--acc);text-decoration:none}
    a:hover{text-decoration:underline}
    #table{margin-top:12px;overflow:auto;max-height:320px;border:1px solid #1f1f1f;border-radius:10px}
    .params{display:flex;gap:8px;flex-wrap:wrap}
    .params .form-row{display:flex;flex-direction:column;gap:4px}
    .params label{font-size:12px;color:#cbd5e1}

    /* Modal */
    .modal-backdrop{position:fixed;inset:0;background:rgba(0,0,0,.6);display:none;align-items:center;justify-content:center;z-index:9999}
    .modal{width:min(980px,92vw);max-height:82vh;background:#0f0f0f;border:1px solid #222;border-radius:14px;overflow:auto;box-shadow:0 10px 40px rgba(0,0,0,.5)}
    .modal header{position:sticky;top:0;background:#0f0f0f;display:flex;align-items:center;justify-content:space-between;gap:10px;padding:12px 14px;border-bottom:1px solid #222}
    .modal header .h{font-weight:700;font-size:1rem}
    .modal .body{padding:12px 14px;display:grid;grid-template-columns:1.2fr .8fr;gap:12px}
    .modal .col{background:#0c0c0c;border:1px solid #191919;border-radius:10px;padding:12px}
    .kv{display:grid;grid-template-columns:180px 1fr;gap:8px;font-size:13px}
    .kv div{padding:2px 0}
    .json{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12px;white-space:pre-wrap;background:#0b0b0b;border:1px solid #191919;border-radius:10px;padding:10px}
    .close{background:#1a1a1a;border-color:#2a2a2a}
    .cta{background:#053d2d;border-color:#0a5c45}
    @media(max-width:1100px){.grid{grid-template-columns:1fr}.cards{grid-template-columns:1fr}#map{height:420px}.modal .body{grid-template-columns:1fr}}
  </style>
</head>
<body>
  <div class="wrap">
    <h1>Microburbs Explorer (Sandbox)</h1>

    <!-- Listings toolbar -->
    <div class="toolbar">
      <input id="suburb" type="text" placeholder="e.g. Belmont North" />
      <select id="sort">
        <option value="newest">Sort: Newest</option>
        <option value="price_desc">Sort: Price (High → Low)</option>
        <option value="price_asc">Sort: Price (Low → High)</option>
        <option value="beds_desc">Sort: Bedrooms (High → Low)</option>
        <option value="beds_asc">Sort: Bedrooms (Low → High)</option>
      </select>
      <select id="type">
        <option value="">All Types</option>
        <option value="House">House</option>
        <option value="Unit">Unit</option>
        <option value="Townhouse">Townhouse</option>
        <option value="Apartment">Apartment</option>
      </select>
      <button class="primary" id="go">Search</button>
    </div>

    <!-- Generic endpoint toolbar -->
    <div class="toolbar2">
      <select id="endpoint">
        <!-- suburb group -->
        <option value="/report_generator/api/suburb/amenity">Suburb: amenities</option>
        <option value="/report_generator/api/suburb/demographics">Suburb: demographics</option>
        <option value="/report_generator/api/suburb/development">Suburb: development</option>
        <option value="/report_generator/api/suburb/ethnicity">Suburb: ethnicity</option>
        <option value="/report_generator/api/suburb/market">Suburb: market (metric/property_type)</option>
        <option value="/report_generator/api/suburb/pocket">Suburb: pocket</option>
        <option value="/report_generator/api/suburb/streets">Suburb: streets</option>
        <option value="/report_generator/api/suburb/risk">Suburb: risk</option>
        <option value="/report_generator/api/suburb/catchments">Suburb: catchments</option>
        <option value="/report_generator/api/suburb/schools">Suburb: schools</option>
        <option value="/report_generator/api/suburb/similar">Suburb: similar</option>
        <option value="/report_generator/api/suburb/info">Suburb: info</option>
        <option value="/report_generator/api/suburb/summary">Suburb: summary</option>
        <option value="/report_generator/api/suburb/zoning">Suburb: zoning</option>
        <option value="/report_generator/api/suburb/properties">Suburb: listings (cards+map)</option>
        <option value="/report_generator/api/suburb/suburbs">Suburb: list by state (paging)</option>
        <!-- property group -->
        <option value="/report_generator/api/property/address">Property: by address</option>
        <option value="/report_generator/api/property/amenity">Property: amenities by id</option>
        <option value="/report_generator/api/property/neighbours">Property: neighbours by id</option>
      </select>
      <div id="paramFields" class="params"></div>
      <button id="go-endpoint">Fetch Endpoint</button>
    </div>

    <div class="grid">
      <div>
        <div class="cards" id="cards"></div>
        <div id="table" class="muted"></div>
      </div>
      <div id="map"></div>
    </div>

    <div class="foot">
      Uses sandbox auth (Bearer <code>test</code>). Two-way highlight: clicking a <b>card</b> selects its marker & opens details; clicking a <b>marker</b> selects & scrolls the card.
    </div>
  </div>

  <!-- Details Modal -->
  <div class="modal-backdrop" id="modalBack">
    <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modalTitle">
      <header>
        <div class="h" id="modalTitle">Details</div>
        <div>
          <button class="close" id="modalClose">Close</button>
          <button class="cta" id="modalZoom">Zoom to</button>
        </div>
      </header>
      <div class="body">
        <div class="col">
          <div class="kv" id="modalKV"></div>
        </div>
        <div class="col">
          <div class="json" id="modalJSON">{}</div>
        </div>
      </div>
    </div>
  </div>

  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
    integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=" crossorigin=""></script>
  <script>
    // ---------------- State ----------------
    let map, layer;
    let markersById = new Map();
    let cardsById = new Map();
    let dataById = new Map();
    let selectedId = null;

    // Marker styles
    const MARKER_DEFAULT = { radius: 7, color: "#4b5563", fillColor: "#93c5fd", fillOpacity: .9, weight: 2 };
    const MARKER_SELECTED = { radius: 10, color: "#22d3ee", fillColor: "#22d3ee", fillOpacity: .95, weight: 3 };

    // Endpoint presets -> which params to show
    const PRESETS = {
      "/report_generator/api/suburb/amenity":        [{key:"suburb",label:"Suburb",ph:"Belmont North"}],
      "/report_generator/api/suburb/demographics":   [{key:"suburb",label:"Suburb",ph:"Belmont North"}],
      "/report_generator/api/suburb/development":    [{key:"suburb",label:"Suburb",ph:"Belmont North"}],
      "/report_generator/api/suburb/ethnicity":      [{key:"suburb",label:"Suburb",ph:"Belmont North"}],
      "/report_generator/api/suburb/market": [
        {key:"suburb",label:"Suburb",ph:"Belmont North"},
        {key:"metric",label:"Metric",ph:"price"},
        {key:"property_type",label:"Property type",ph:"all"}
      ],
      "/report_generator/api/suburb/pocket":         [{key:"suburb",label:"Suburb",ph:"Belmont North"}],
      "/report_generator/api/suburb/streets":        [{key:"suburb",label:"Suburb",ph:"Belmont North"}],
      "/report_generator/api/suburb/risk":           [{key:"suburb",label:"Suburb",ph:"Belmont North"}],
      "/report_generator/api/suburb/catchments":     [{key:"suburb",label:"Suburb",ph:"Belmont North"}],
      "/report_generator/api/suburb/schools":        [{key:"suburb",label:"Suburb",ph:"Belmont North"}],
      "/report_generator/api/suburb/similar":        [{key:"suburb",label:"Suburb",ph:"Belmont North"}],
      "/report_generator/api/suburb/info":           [{key:"suburb",label:"Suburb",ph:"Belmont North"}],
      "/report_generator/api/suburb/summary":        [{key:"suburb",label:"Suburb",ph:"Belmont North"}],
      "/report_generator/api/suburb/zoning":         [{key:"suburb",label:"Suburb",ph:"Belmont North"}],
      "/report_generator/api/suburb/properties":     [{key:"suburb",label:"Suburb",ph:"Belmont North"}], // cards+map
      "/report_generator/api/suburb/suburbs": [
        {key:"state",label:"State",ph:"VIC"},
        {key:"page",label:"Page",ph:"50"},
        {key:"limit",label:"Limit",ph:"4"},
      ],
      "/report_generator/api/property/address":      [{key:"address",label:"Address",ph:"27 Arlington Street, Belmont North"}],
      "/report_generator/api/property/amenity":      [{key:"id",label:"GNAF PID (id)",ph:"GANSW704074813"}],
      "/report_generator/api/property/neighbours":   [{key:"id",label:"GNAF PID (id)",ph:"GANSW704074813"}],
    };

    // ---------------- Map ----------------
    function initMap(){
      map = L.map('map').setView([-33.015, 151.67], 13);
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {maxZoom:19, attribution:'&copy; OpenStreetMap'}).addTo(map);
      layer = L.layerGroup().addTo(map);
    }

    // ---------------- Utils ----------------
    function fmtMoney(n){ if(n===null||n===undefined||isNaN(n)) return "—"; return new Intl.NumberFormat('en-AU',{style:'currency',currency:'AUD',maximumFractionDigits:0}).format(n); }
    function safe(v,fallback="—"){ if(v===null||v===undefined) return fallback; if(typeof v==="string" && ["","none","nan","null"].includes(v.toLowerCase())) return fallback; return v; }
    const byDate=(a,b)=> (new Date(b.listing_date)-new Date(a.listing_date));
    const byPriceAsc=(a,b)=> ((a.price??1e18)-(b.price??1e18));
    const byPriceDesc=(a,b)=> ((b.price??-1)-(a.price??-1));
    const byBedsAsc=(a,b)=> ((a.attributes?.bedrooms??-1)-(b.attributes?.bedrooms??-1));
    const byBedsDesc=(a,b)=> ((b.attributes?.bedrooms??-1)-(a.attributes?.bedrooms??-1));
    function sortData(items,how){ const copy=items.slice(); if(how==="price_asc") copy.sort(byPriceAsc); else if(how==="price_desc") copy.sort(byPriceDesc); else if(how==="beds_asc") copy.sort(byBedsAsc); else if(how==="beds_desc") copy.sort(byBedsDesc); else copy.sort(byDate); return copy; }
    function getId(r){ if(r.gnaf_pid) return r.gnaf_pid; const lat=r.coordinates?.latitude, lon=r.coordinates?.longitude; return `${r.area_name||"addr"}|${lat},${lon}`; }
    function flatten(obj,prefix="",out={}){ if(obj && typeof obj==="object" && !Array.isArray(obj)){ for(const [k,v] of Object.entries(obj)){ const key = prefix?`${prefix}.${k}`:k; if(v && typeof v==="object" && !Array.isArray(v)) flatten(v,key,out); else out[key]=v; } } return out; }

    // ---------------- Selection ----------------
    function clearSelection(){
      if(!selectedId) return;
      const m=markersById.get(selectedId), c=cardsById.get(selectedId);
      if(m) m.setStyle(MARKER_DEFAULT);
      if(c) c.classList.remove("selected");
      selectedId=null;
    }
    function select(id, opts={fly:true,open:true,scroll:true,modal:true}){
      if(!id) return;
      if(selectedId===id){ if(opts.modal) openModal(id); return; }
      clearSelection(); selectedId=id;
      const m=markersById.get(id), c=cardsById.get(id);
      if(m){ m.setStyle(MARKER_SELECTED).bringToFront(); if(opts.fly) map.setView(m.getLatLng(), Math.max(map.getZoom(),15), {animate:true}); if(opts.open) m.openPopup(); }
      if(c){ c.classList.add("selected"); if(opts.scroll) c.scrollIntoView({behavior:"smooth",block:"center"}); }
      if(opts.modal) openModal(id);
    }

    // ---------------- Modal ----------------
    const modalBack=document.getElementById("modalBack");
    const modalTitle=document.getElementById("modalTitle");
    const modalKV=document.getElementById("modalKV");
    const modalJSON=document.getElementById("modalJSON");
    const modalClose=document.getElementById("modalClose");
    const modalZoom=document.getElementById("modalZoom");
    modalClose.addEventListener("click",()=>modalBack.style.display="none");
    modalBack.addEventListener("click",(e)=>{ if(e.target===modalBack) modalBack.style.display="none"; });
    modalZoom.addEventListener("click",()=>{ if(!selectedId) return; const m=markersById.get(selectedId); if(m) map.setView(m.getLatLng(),17,{animate:true}); });

    function openModal(id){
      const item = dataById.get(id);
      if(!item){ modalBack.style.display="none"; return; }

      // Listings (cards+map)
      if(item.coordinates){
        const addr=item.area_name||"Property";
        const price=fmtMoney(item.price);
        const beds=safe(item.attributes?.bedrooms);
        const baths=safe(item.attributes?.bathrooms);
        const land=safe(item.attributes?.land_size);
        const type=safe(item.property_type,"Property");
        const date=item.listing_date? new Date(item.listing_date).toLocaleDateString('en-AU'):"—";
        modalTitle.textContent=addr;
        const rows=[
          ["Price",price],["Type",type],["Listed",date],["Bedrooms",beds],["Bathrooms",baths],["Land size",land],
          ["Street",item.address?.street??"—"],["Suburb",item.address?.sal??"—"],["State",item.address?.state??"—"],
          ["SA1",item.address?.sa1??"—"],["GNAF PID",item.gnaf_pid??"—"],
          ["Coordinates", item.coordinates? `${item.coordinates.latitude?.toFixed(6)}, ${item.coordinates.longitude?.toFixed(6)}`:"—"],
        ];
        // Add a tidy "Highlights" panel extracted from description bullets if any
        const desc = (item.attributes?.description||"").replaceAll("\\n","\n").split("\n").filter(s=>s.trim().startsWith("- "));
        const descRows = desc.slice(0,6).map(s=>["Feature", s.replace(/^-+\s*/,"")]);

        modalKV.innerHTML = rows.concat(descRows).map(([k,v])=>`<div class="muted">${k}</div><div>${v}</div>`).join("");
        modalJSON.textContent = JSON.stringify({
          price:item.price, property_type:item.property_type, listing_date:item.listing_date,
          bedrooms:item.attributes?.bedrooms, bathrooms:item.attributes?.bathrooms,
          land_size:item.attributes?.land_size, gnaf_pid:item.gnaf_pid, sa1:item.address?.sa1
        }, null, 2);
      } else {
        // Generic item -> show a neat KV list from flattened keys
        modalTitle.textContent = item.area_name || item.address || item.id || "Details";
        const flat = flatten(item);
        const keys = Object.keys(flat);
        // prioritise common keys first
        const order = ["area_name","area_level","suburb","state","sa1","sa2","sa3","postcode","gnaf_pid","id","lat","lon","coordinates.latitude","coordinates.longitude"];
        keys.sort((a,b)=>{
          const ia=order.indexOf(a), ib=order.indexOf(b);
          if(ia!==-1 && ib!==-1) return ia-ib;
          if(ia!==-1) return -1;
          if(ib!==-1) return 1;
          return a.localeCompare(b);
        });
        const top = keys.slice(0,28); // keep it readable
        modalKV.innerHTML = top.map(k=>`<div class="muted">${k}</div><div>${safe(flat[k])}</div>`).join("");
        modalJSON.textContent = JSON.stringify(item, null, 2);
      }
      modalBack.style.display="flex";
    }

    // ---------------- Fetchers ----------------
    async function fetchListings(suburb, typeFilter, sortKey){
      const res = await fetch(`/api/properties?` + new URLSearchParams({suburb}));
      if(!res.ok){ throw new Error(`API ${res.status}`); }
      const data = await res.json();
      let items = data.results || [];
      if(typeFilter) items = items.filter(r => (r.property_type||"").toLowerCase() === typeFilter.toLowerCase());
      return sortData(items, sortKey);
    }

    // generic proxy
    async function fetchEndpoint(path, params){
      const qs = new URLSearchParams({ path, ...params });
      const res = await fetch(`/api/fetch?${qs.toString()}`);
      if(!res.ok){ const txt=await res.text(); throw new Error(`Endpoint error ${res.status}: ${txt}`); }
      const data = await res.json();
      return Array.isArray(data) ? data : (data.results || data.items || []);
    }

    // ---------------- Renderers ----------------
    function renderListings(items){
      const cards = document.getElementById("cards");
      cards.innerHTML = "";
      cardsById.clear(); markersById.clear(); dataById.clear(); layer.clearLayers();
      document.getElementById("table").innerHTML = "";

      if(!items.length){ cards.innerHTML = `<div class="empty">No results.</div>`; return; }

      const boundsPts = [];
      items.forEach(r=>{
        const id = getId(r); dataById.set(id, r);
        // card
        const addr=r.area_name??"—", price=fmtMoney(r.price);
        const beds=safe(r.attributes?.bedrooms), baths=safe(r.attributes?.bathrooms), land=safe(r.attributes?.land_size);
        const type=safe(r.property_type,"Property");
        const date=r.listing_date? new Date(r.listing_date).toLocaleDateString('en-AU'):"—";
        const coordsTxt=r.coordinates? `${r.coordinates.latitude?.toFixed(5)}, ${r.coordinates.longitude?.toFixed(5)}`:"—";

        const el=document.createElement("div");
        el.className="card"; el.dataset.id=id;
        el.innerHTML=`
          <div class="row">
            <span class="pill">${type}</span>
            <span class="pill">Listed: ${date}</span>
            <span class="pill">${coordsTxt}</span>
          </div>
          <div class="title">${addr}</div>
          <div class="muted">${(r.address?.street||"")} ${safe(r.address?.sal,"")}, ${safe(r.address?.state,"")}</div>
          <div class="row">
            <div>💰 <b>${price}</b></div>
            <div class="muted">🛏 ${beds}</div>
            <div class="muted">🛁 ${baths}</div>
            <div class="muted">📐 ${land}</div>
          </div>
          <div class="muted">${(r.attributes?.description||"").slice(0,220).replaceAll("\\n"," ")}...</div>
        `;
        el.addEventListener("click",()=>select(id,{fly:true,open:true,scroll:true,modal:true}));
        cards.appendChild(el); cardsById.set(id, el);

        // marker
        const lat=r.coordinates?.latitude, lon=r.coordinates?.longitude;
        if(typeof lat==="number" && typeof lon==="number"){
          const marker=L.circleMarker([lat,lon], MARKER_DEFAULT)
            .bindPopup(`<b>${addr}</b><br/>${price}`)
            .on("click",()=>select(id,{fly:false,open:true,scroll:true,modal:true}));
          layer.addLayer(marker); markersById.set(id, marker); boundsPts.push([lat,lon]);
        }
      });

      if(boundsPts.length){ const b=L.latLngBounds(boundsPts); map.fitBounds(b.pad(.15)); }
    }

    function renderTable(items){
      const table = document.getElementById("table");
      if(!items || !items.length){ table.innerHTML="<div class='empty' style='padding:10px;'>No rows.</div>"; return; }

      const rows = items.map(it=>flatten(it));
      const allCols = Array.from(rows.reduce((s,r)=>{Object.keys(r).forEach(k=>s.add(k)); return s;}, new Set()));
      const cols = allCols.slice(0, 14);

      let html = "<table style='width:100%; border-collapse:collapse; font-size:13px;'>";
      html += "<thead><tr>";
      for (const c of cols) html += `<th style="position:sticky;top:0;background:#0f0f0f;border-bottom:1px solid #222;text-align:left;padding:6px;">${c}</th>`;
      html += "</tr></thead><tbody>";

      rows.forEach((r, idx)=>{
        const item = items[idx];
        html += `<tr data-row="${idx}" style="border-top:1px solid #1f1f1f; cursor:pointer">`;
        for(const c of cols){
          let val = r[c];
          if(typeof val==="number" && !isFinite(val)) val=null;
          if(val===null || val===undefined) val = "—";
          html += `<td style="padding:6px; border-right:1px solid #111;">${String(val)}</td>`;
        }
        html += "</tr>";
      });

      html += "</tbody></table>";
      table.innerHTML = html;

      // Row click -> open modal with clean KV view
      table.querySelectorAll("tbody tr").forEach((tr, idx)=>{
        tr.addEventListener("click", ()=>{
          // register under a temp id to reuse the modal
          const tmpId = "_row_"+idx;
          dataById.set(tmpId, items[idx]);
          selectedId = tmpId; // for modalZoom to work if coords present later
          openModal(tmpId);
        });
      });
    }

    // ---------------- Endpoint UI ----------------
    const endpointSel = document.getElementById("endpoint");
    const paramFields = document.getElementById("paramFields");

    function buildParamInputs(){
      const path = endpointSel.value;
      const spec = PRESETS[path] || [];
      paramFields.innerHTML = spec.map(s=>`
        <div class="form-row">
          <label for="p-${s.key}">${s.label}</label>
          <input id="p-${s.key}" type="text" placeholder="${s.ph||''}" />
        </div>
      `).join("");
      // Pre-fill suburb from top search if relevant
      const topSuburb = document.getElementById("suburb").value.trim();
      const el = document.getElementById("p-suburb");
      if(el && topSuburb) el.value = topSuburb;
    }
    endpointSel.addEventListener("change", buildParamInputs);
    buildParamInputs();

    // ---------------- Orchestration ----------------
    function currentInputs(){ return {
      suburb: document.getElementById("suburb").value.trim() || "Belmont North",
      sort: document.getElementById("sort").value,
      type: document.getElementById("type").value,
    }; }

    async function runSearch(){
      const { suburb, type, sort } = currentInputs();
      try{
        const items = await fetchListings(suburb, type, sort);
        clearSelection(); renderListings(items);
        history.replaceState({}, "", `/?suburb=${encodeURIComponent(suburb)}&sort=${sort}&type=${type}`);
      }catch(err){ alert(err.message); }
    }

    async function runEndpoint() {
      const path = endpointSel.value;

      // Collect params from dynamic inputs
      const params = {};
      (PRESETS[path] || []).forEach(s => {
        const v = (document.getElementById(`p-${s.key}`)?.value || "").trim();
        if (v) params[s.key] = v;
      });

      try {
        // call /api/fetch (backend proxy)
        const qs = new URLSearchParams({ path, ...params });
        const res = await fetch(`/api/fetch?${qs.toString()}`);
        if (!res.ok) {
          const txt = await res.text();
          alert(`Endpoint error ${res.status}: ${txt}`);
          return;
        }
        const data = await res.json();

        // NEW: robust extraction of rows from any shape
        const items = extractItems(data);

        // Heuristic: lists with coordinates get cards + map; else table
        const looksLikeListings = items[0] && items[0].coordinates;
        if (looksLikeListings) {
          clearSelection();
          renderListings(items);
          document.getElementById("table").innerHTML = ""; // optional
        } else {
          markersById.clear(); cardsById.clear(); dataById.clear(); layer.clearLayers();
          document.getElementById("cards").innerHTML = "<div class='empty'>Non-listing endpoint. See table below.</div>";
          renderTable(items);
        }
      } catch (err) {
        alert(err.message);
      }
    }

    // Init
    initMap();
    // Hydrate
    const paramsURL = new URLSearchParams(location.search);
    document.getElementById("suburb").value = paramsURL.get("suburb") || "Belmont North";
    document.getElementById("sort").value   = paramsURL.get("sort")   || "newest";
    document.getElementById("type").value   = paramsURL.get("type")   || "";

    // Events
    document.getElementById("go").addEventListener("click", runSearch);
    document.getElementById("suburb").addEventListener("keydown", e=>{ if(e.key==="Enter") runSearch(); });
    document.getElementById("go-endpoint").addEventListener("click", runEndpoint);

    // First load
    runSearch();

    // Convert any API shape into an array of items for the table/cards.
    function extractItems(data) {
      // Already an array?
      if (Array.isArray(data)) return data;

      // Common wrappers -> arrays or single objects
      const preferredKeys = [
        "results","items",
        "information","demographics","market","pocket","streets",
        "neighbours","neighbors","amenities","amenity",
        "info","summary","zoning","risk","development",
        "schools","catchments","ethnicity","suburbs",
        "property","properties"
      ];

      if (data && typeof data === "object") {
        // 1) obvious keys first
        for (const k of preferredKeys) {
          const v = data[k];
          if (Array.isArray(v)) return v;
          if (v && typeof v === "object") return [v]; // e.g., "information": { ... }
        }
        // 2) first array anywhere in the object
        for (const v of Object.values(data)) {
          if (Array.isArray(v)) return v;
        }
        // 3) last resort: treat the whole object as a single row
        return [data];
      }
      // otherwise nothing usable
      return [];
    }
  </script>
</body>
</html>
"""

@app.route("/")
def index():
    return render_template_string(INDEX_HTML)

# ---------- Specific: for-sale listings by suburb (cards + map) ----------
@app.get("/api/properties")
def api_properties():
    suburb = request.args.get("suburb","").strip()
    if not suburb:
        return json_response({"error":"missing suburb"}, status=400)

    key=("properties", suburb.lower())
    cached=cache_get(key)
    if cached: return json_response(cached)

    url=f"https://www.microburbs.com.au/report_generator/api/suburb/properties?{urlencode({'suburb':suburb})}"
    headers={
        "Authorization": f"Bearer {MICROBURBS_AUTH}",
        "Accept":"application/json",
        "Content-Type":"application/json",
        "User-Agent":"microburbs-demo/1.0",
    }
    try:
        r=requests.get(url, headers=headers, timeout=25)
        r.raise_for_status()
        data=r.json()
    except requests.exceptions.RequestException as e:
        return json_response({"error":f"Upstream error: {e}"}, status=502)
    except json.JSONDecodeError:
        return json_response({"error":"Invalid JSON from upstream."}, status=502)

    # gentle normalisation
    def norm(v):
        if isinstance(v,str) and v.strip().lower() in {"","nan","none","null"}:
            return None
        return v
    for item in data.get("results",[]):
        item["price"]=norm(item.get("price"))
        attrs=item.get("attributes") or {}
        attrs["bathrooms"]=norm(attrs.get("bathrooms"))
        attrs["bedrooms"]=norm(attrs.get("bedrooms"))
        attrs["land_size"]=norm(attrs.get("land_size"))
        attrs["building_size"]=norm(attrs.get("building_size"))
        item["attributes"]=attrs

    cache_set(key,data)
    return json_response(data)

# ---------- Generic proxy for all other endpoints ----------
# Example: /api/fetch?path=/report_generator/api/suburb/amenity&suburb=Belmont%20North
@app.get("/api/fetch")
def api_fetch():
    path = request.args.get("path","").strip()
    if not path.startswith("/report_generator/api/"):
        return json_response({"error":"path must start with /report_generator/api/"}, status=400)

    params = {k:v for k,v in request.args.items() if k!="path"}
    url=f"https://www.microburbs.com.au{path}"
    if params:
        url=f"{url}?{urlencode(params)}"

    key=("fetch", url.lower())
    cached=cache_get(key)
    if cached: return json_response(cached)

    headers={
        "Authorization": f"Bearer {MICROBURBS_AUTH}",
        "Accept":"application/json",
        "Content-Type":"application/json",
        "User-Agent":"microburbs-demo/1.0",
    }
    try:
        r=requests.get(url, headers=headers, timeout=30)
        r.raise_for_status()
        data=r.json()
    except requests.exceptions.RequestException as e:
        return json_response({"error":f"Upstream error: {e}"}, status=502)
    except json.JSONDecodeError:
        return json_response({"error":"Invalid JSON from upstream."}, status=502)

    cache_set(key, data)
    return json_response(data)

if __name__ == "__main__":
    app.run(host=APP_HOST, port=APP_PORT, debug=APP_DEBUG)
