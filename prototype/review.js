"use strict";

const $ = id => document.getElementById(id);
const types = {film:"Film", short:"Krótki metraż", marathon:"Maraton", collection:"Zestaw filmów",
    stage:"Opera, balet lub teatr", concert:"Koncert", festival:"Festiwal", special:"Pokaz specjalny"};
const names = {original_title:"Tytuł oryginalny", director:"Reżyseria", cast:"Obsada", genres:"Gatunki",
    production_year:"Produkcja", release_year:"Premiera", tmdb_id:"TMDB", note:"Uzasadnienie"};
const norm = v => String(v ?? "").toLowerCase().normalize("NFD").replace(/\p{M}/gu,"").replaceAll("ł","l");
const date = value => new Date(value).toLocaleString("pl",{timeZone:"Europe/Warsaw",dateStyle:"medium",timeStyle:"short"});
const tmdb = id => "https://www.themoviedb.org/movie/"+id;
let data, current, dirty = false, rejected, merge, saving = false, timer;

function node(tag, value) {
    const element = document.createElement(tag);
    if (value != null) element.textContent = value;
    return element;
}
function link(label, url) {
    const a = node("a",label+" ↗");
    a.href = url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    return a;
}
function button(label, fn) {
    const b = node("button",label);
    b.type = "button";
    b.onclick = fn;
    return b;
}
function notice(message, error=false) {
    clearTimeout(timer);
    $("status").hidden = false;
    $("status").textContent = message;
    if (!error) timer = setTimeout(()=> $("status").hidden=true,3500);
}
function count(row) {
    return $("venue").value ? row.venues[$("venue").value] || 0 : row.count;
}
function issues(row) {
    const film = row.film;
    if (!["film","short"].includes(film.event_type)) return [];
    return [!film.tmdb_id && "TMDB", !film.director && "reżyseria",
        !film.genres && "gatunek", !(film.production_year || film.release_year) && "rok"].filter(Boolean);
}
function draw() {
    const all = data.rows.filter(r=>count(r));
    const films = all.filter(r=>["film","short"].includes(r.film.event_type));
    const total = films.reduce((a,r)=>a+count(r),0);
    $("scope").textContent="Statystyki obejmują filmy i krótkie metraże. Pozostałe grupy wydarzeń: "+(all.length-films.length)+".";
    $("metrics").replaceChildren();
    for (const [label,field] of [["Reżyseria","director"],["Gatunek","genres"],["Rok filmu","year"],["Tożsamość TMDB","tmdb_id"]]) {
        const filled = films.filter(({film:f})=>field==="year" ? f.production_year || f.release_year : f[field]);
        const shows = filled.reduce((a,r)=>a+count(r),0);
        const box = node("div",label);
        box.append(node("strong",total ? Math.round(shows/total*1000)/10+"%" : "—"),
            node("span",shows+"/"+total+" seansów · "+filled.length+"/"+films.length+" grup"));
        $("metrics").append(box);
    }
    const query = norm($("query").value.trim());
    const list = all.filter(r=>{
        if (!norm([r.title,r.film.original_title,r.film.director,r.film.tmdb_id].join(" ")).includes(query)) return false;
        switch ($("filter").value) {
            case "gaps": return issues(r).length;
            case "suggestions": return !r.film.tmdb_id && r.candidates.length;
            case "unmatched": return issues(r).includes("TMDB");
            case "year": return issues(r).includes("rok");
            case "events": return !["film","short"].includes(r.film.event_type);
            case "changed": return r.history.length;
            default: return true;
        }
    }).sort((a,b)=>count(b)-count(a) || a.title.localeCompare(b.title,"pl"));
    $("total").textContent=list.length;
    $("list").replaceChildren();
    for (const r of list) {
        const entry = button("",()=>select(r,true));
        entry.dataset.key = r.key;
        entry.setAttribute("aria-pressed",String(current?.key===r.key));
        entry.append(node("b",r.title),node("span",count(r)+" seansów · "+(issues(r).join(", ") || types[r.film.event_type])
            +(r.history.length ? " · sprawdzano" : "")));
        $("list").append(entry);
    }
    if (!list.length) $("list").append(node("p","Brak wyników dla tych filtrów."));
    if (!dirty && !list.includes(current)) select(list[0]);
}

function select(row,clicked=false) {
    if (saving || (dirty && !confirm("Porzucić niezapisane zmiany?"))) return;
    current = row;
    dirty = false;
    $("editor").hidden = !row;
    document.querySelectorAll("#list button").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.key===row?.key)));
    if (!row) return;
    const change = row.history[0]?.decision || {};
    rejected = new Set(change.rejected || []);
    merge = change.merge_into;
    $("title").textContent = row.title;
    $("meta").textContent = row.count+" seansów · "+(row.version==="ukrainian" ? "wersja ukraińska" : types[row.film.event_type]);
    $("cinemas").textContent = Object.keys(row.venues).join(" · ");
    const f=row.film;
    $("credits").textContent=[f.original_title, f.director, f.production_year || f.release_year, f.genres, f.cast].filter(Boolean).join(" · ");
    $("sources").replaceChildren();
    for (const source of row.base.source_urls || []) {
        try {
            const url = new URL(source);
            if (["https:","http:"].includes(url.protocol)) $("sources").append(link(url.hostname,url.href));
        } catch { /* Invalid evidence URL. */ }
    }
    $("identity").replaceChildren(link("Szukaj w TMDB","https://www.themoviedb.org/search/movie?query="+encodeURIComponent(row.film.original_title || row.title)));
    if (row.original) $("identity").append(link("Źródłowy numer "+row.original,tmdb(row.original)),
        button("Odrzuć numer źródłowy",()=>reject(row.original)));
    $("lookup").value="";
    for (const id of Object.keys(names)) {
        $(id).value = change[id] ?? "";
        $(id).placeholder = row.base[id] || (id==="note" ? "Źródło decyzji" : "Brak danych");
    }
    $("event_type").replaceChildren(new Option("Automatycznie","",true,true));
    for (const [value,name] of Object.entries(types)) $("event_type").add(new Option(name,value));
    $("event_type").value=change.event_type || "";
    $("undo").hidden=!row.history.length;
    $("history").replaceChildren();
    for (const h of row.history) {
        const values = Object.entries(h.decision).map(([k,v])=>{
            if (k==="event_type") return types[v];
            if (k==="merge_into") return "Grupa docelowa: "+(data.rows.find(r=>r.key===v)?.title || "poza tygodniem");
            return (names[k] || "Odrzucone")+": "+v;
        });
        $("history").append(node("p",date(h.changed)+" · "+(values.join(" / ") || "Przywrócono dane źródłowe")));
    }
    if (!row.history.length) $("history").append(node("p","Brak zapisanych decyzji."));
    suggestions();
    if (clicked) $("editor").scrollIntoView({block:"start"});
}

function reject(id) {
    rejected.add(id);
    if (+$("tmdb_id").value===id) $("tmdb_id").value="";
    dirty=true;
    merge=null;
    suggestions();
}

function suggestions() {
    const chosen = +$("tmdb_id").value || (rejected.has(current.original) ? null : current.original);
    const query = norm($("lookup").value.trim());
    const ids = query ? Object.keys(data.catalogue).filter(id=>{
        const item = data.catalogue[id];
        return query===id || norm([item.original_title,item.display_title].join(" ")).includes(query);
    }).map(Number) : [...new Set([chosen,...current.candidates])].filter(Boolean);
    $("matches").replaceChildren();
    for (const id of ids.filter(i=>!rejected.has(i)).slice(0,6)) {
        const f = data.catalogue[id] || {};
        const line = node("div"), copy = node("div");
        line.className="choice";
        copy.append(link((f.display_title || f.original_title || "TMDB")+" · "+id,tmdb(id)),
            node("p",[f.original_title,f.release_year,f.director,f.genres,f.cast].filter(Boolean).join(" · ") || "Poza lokalnym katalogiem. Sprawdź numer przed zapisem."));
        line.append(copy);
        if (chosen!==id) line.append(button("Wybierz",()=>{
            $("tmdb_id").value=id;
            dirty=true;
            merge=null;
            $("lookup").value="";
            suggestions();
        }));
        else line.append(node("strong","Wybrano"));
        line.append(button("Odrzuć",()=>reject(id)));
        $("matches").append(line);
    }
    if (!$("matches").childElementCount) $("matches").append(node("p","Brak dopasowań w lokalnym katalogu."));
    $("blocked").replaceChildren();
    for (const id of rejected) $("blocked").append(button("Przywróć odrzucony "+id,()=>{
        rejected.delete(id); dirty=true; suggestions();
    }));
    $("merge").replaceChildren();
    if (chosen) {
        const targets = data.rows.filter(r=>r.key!==current.key && r.version===current.version && r.original===chosen && r.film.tmdb_id===chosen);
        if (targets.length) {
            const label=node("label","Połącz seanse z grupą w tej samej wersji");
            const select=node("select");
            select.add(new Option("Zachowaj oddzielne grupy",""));
            for (const r of targets) select.add(new Option(r.title+" · "+Object.keys(r.venues).join(", "),r.key));
            select.value=merge || "";
            select.onchange=()=>{merge=select.value;dirty=true;};
            label.append(select);
            $("merge").append(label,node("p","Po połączeniu repertuar wyświetli opis grupy docelowej. Sprawdź wersję i rodzaj seansu."));
        }
    }
}

async function request(payload) {
    const response = await fetch("/review-data",{method:payload?"POST":"GET",cache:"no-store",
        headers:{"X-Review":"1","Content-Type":"application/json"},body:payload ? JSON.stringify(payload):undefined});
    if (response.status===409) throw Error("Dane zmieniły się w innej karcie. Odśwież panel.");
    if (!response.ok) throw Error(payload ? "Nie zapisano. Sprawdź pola, odrzucone numery i grupę docelową." :
        "Nie udało się odczytać danych. Uruchom podgląd z --reviews i zapisaną migawką.");
    return response.json();
}

async function save(undo=false) {
    if (saving || !current) return;
    let decision=null;
    if (!undo) {
        decision={rejected:[...rejected]};
        for (const id of [...Object.keys(names),"event_type"]) {
            const value=$(id).value.trim();
            if (value) decision[id]=$(id).type==="number" ? Number(value) : value;
        }
        if (merge) {
            decision.merge_into=merge;
            decision.tmdb_id ||= current.original;
        }
        if (current.original && decision.tmdb_id && current.original!==decision.tmdb_id && !rejected.has(current.original))
            return notice("Najpierw odrzuć poprzedni numer TMDB.",true);
        if (rejected.has(decision.tmdb_id)) return notice("Ten numer został odrzucony. Najpierw go przywróć.",true);
    }
    const {key,title,history}=current;
    saving=true;
    $("edit").inert=true;
    try {
        data=await request({key,revision:history[0]?.revision || 0,decision});
        dirty=false;
        saving=false;
        select(data.rows.find(r=>r.key===key));
        draw();
        notice((undo?"Cofnięto zmianę · ":"Zapisano · ")+title);
    } catch (error) {notice(error.message,true);}
    finally {saving=false;$("edit").inert=false;}
}

$("edit").onsubmit=e=>{e.preventDefault();save();};
$("undo").onclick=()=>{if (confirm("Przywrócić poprzedni stan tej grupy?")) save(true);};
$("edit").oninput=e=>{if(e.target.id!=="lookup") dirty=true;};
$("lookup").oninput=suggestions;
$("tmdb_id").oninput=()=>{merge=null;suggestions();};
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue=true;}});
request().then(result=>{
    data=result;
    $("stamp").textContent="Zapis z "+date(data.as_of);
    for(const v of [...new Set(data.rows.flatMap(r=>Object.keys(r.venues)))].sort((a,b)=>a.localeCompare(b,"pl")))
        $("venue").add(new Option(v,v));
    $("query").oninput=$("filter").onchange=$("venue").onchange=draw;
    draw();
}).catch(e=>notice(e.message,true));
