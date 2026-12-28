#!/usr/bin/env python3
"""Mise a jour du guide sport CANAL+ La Totale.
usage: maj.py [--hist historique.json] [--out DOSSIER] [--cache DOSSIER]
Lit des guides TV XMLTV publics, classe chaque programme et ecrit guide.json + historique.json."""
import argparse, collections, csv, datetime as D, gzip, io, json, os, re, sys, unicodedata, urllib.request
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo
PARIS = ZoneInfo('Europe/Paris'); UTC = D.timezone.utc
RAW = 'https://raw.githubusercontent.com/'
SRC = {  # nom: (url, obligatoire)
 'canal':     (RAW+'riverpso/epg/main/epg.xml.gz', True),
 'bein':      (RAW+'la-dolce-data/calcio-epg/main/bein.xml.gz', True),
 'eurosport': (RAW+'waastudios/Cathy-epg/master/data/epg.xml.gz', True),
 'france':    (RAW+'hectorzin/epg/main/guides/guide-fr.xml', False),
 'xmltvfr':   ('https://xmltvfr.fr/xmltv/xmltv_fr.xml.gz', False),  # seulement si le domaine est autorise
}
OF = RAW+'openfootball/'
CAL = [  # calendriers officiels : date exacte des matchs
 (OF+'football.json/master/{s}/en.1.json','Europe/London'), (OF+'football.json/master/{s}/de.1.json','Europe/Berlin'),
 (OF+'football.json/master/{s}/pt.1.json','Europe/Lisbon'), (OF+'worldcup.json/master/2026/worldcup.json',None)]

# NFL : calendrier complet de la saison (heures de New York)
NFL_CSV = RAW+'nflverse/nfldata/master/data/games.csv'
NFL = dict(z.split(':') for z in "ARI:Arizona Cardinals|ATL:Atlanta Falcons|BAL:Baltimore Ravens|BUF:Buffalo Bills|CAR:Carolina Panthers|CHI:Chicago Bears|CIN:Cincinnati Bengals|CLE:Cleveland Browns|DAL:Dallas Cowboys|DEN:Denver Broncos|DET:Detroit Lions|GB:Green Bay Packers|HOU:Houston Texans|IND:Indianapolis Colts|JAX:Jacksonville Jaguars|KC:Kansas City Chiefs|LA:Los Angeles Rams|LAC:Los Angeles Chargers|LV:Las Vegas Raiders|MIA:Miami Dolphins|MIN:Minnesota Vikings|NE:New England Patriots|NO:New Orleans Saints|NYG:New York Giants|NYJ:New York Jets|PHI:Philadelphia Eagles|PIT:Pittsburgh Steelers|SEA:Seattle Seahawks|SF:San Francisco 49ers|TB:Tampa Bay Buccaneers|TEN:Tennessee Titans|WAS:Washington Commanders".split('|'))
# ESPN : calendriers publics des autres competitions (facultatif : sans reponse, l'app s'en passe). etiquette -> (adresse, jours passes a couvrir)
ESPN_URL = 'https://site.api.espn.com/apis/site/v2/sports/{}/scoreboard?dates={}&limit=500'  # un mois a la fois (AAAAMM) : ESPN refuse les periodes depuis septembre 2026
ESPN = {'nba':('basketball/nba',20),'nhl':('hockey/nhl',20),'fra.coupe':('soccer/fra.coupe_de_france',45),'fra.2':('soccer/fra.2',45),'tur.1':('soccer/tur.1',45),
 'uefa.cl':('soccer/uefa.champions',45),'uefa.el':('soccer/uefa.europa',45),'uefa.ecl':('soccer/uefa.europa.conf',45),'eng.lc':('soccer/eng.league_cup',45),'eng.2':('soccer/eng.2',45),'ger.2':('soccer/ger.2',45),'ger.cup':('soccer/ger.dfb_pokal',45),
 'Europe/London':('soccer/eng.1',45),'Europe/Berlin':('soccer/ger.1',45),'Europe/Lisbon':('soccer/por.1',45),
 'top14':('rugby/270559',45),'rchamp':('rugby/271937',45),'rchal':('rugby/272073',45)}

# ---------- chaines ----------
# ordre de la numerotation CANAL+ : 9-12, 66-72, 231-248 (Live), 250, 252-259 (Eurosport 360), 284-290 (beIN MAX)
CH = [('cplus','CANAL+','CANAL+'),('s360','CANAL+ Sport 360','CANAL+'),('foot','CANAL+ Foot','CANAL+'),('sport','CANAL+ Sport','CANAL+')]
CH += [(f'bein{i}',f'beIN SPORTS {i}','beIN SPORTS') for i in (1,2,3)] + [('euro1','Eurosport 1','Eurosport'),('euro2','Eurosport 2','Eurosport'),('golf','GOLF+','CANAL+')]
CH += [(f'live{i}',f'CANAL+ Live {i}','CANAL+ Live') for i in range(1,19)] + [('pl','CANAL+ Premier League','CANAL+')]
CH += [(f'e360_{i}',f'Eurosport 360 {i}','Eurosport') for i in range(1,9)] + [(f'max{i}',f'beIN SPORTS MAX {i}','beIN SPORTS') for i in range(4,11)]
MAP = {
 'canal': {'CANAL+.fr':'cplus','CANAL+FOOT.fr':'foot','CANAL+SPORT.fr':'sport','CANAL+SPORT360.fr':'s360',
           **{f'CANAL+LIVE.{i}.fr':f'live{i}' for i in range(1,19)}},
 'bein': {**{f'beIN_SPORTS_{i}_FR.custom':f'bein{i}' for i in (1,2,3)}, **{f'beIN_SPORTS_MAX_{i}_FR.custom':f'max{i}' for i in range(4,11)}},
 'eurosport': {'eurosport.1':'euro1','eurosport.2':'euro2'},
 'france': {'CanalPlusFoot.fr@SD':'foot','CanalPlusSport360.fr@SD':'s360','CanalPlus.fr@SD':'cplus','CanalPlusSport.fr@SD':'sport',
            'CanalPlusPremierLeague.fr@SD':'pl','GolfPlus.fr@SD':'golf','Eurosport1.fr@France':'euro1','Eurosport2.fr@France':'euro2'},
 'xmltvfr': {'CanalPlus.fr':'cplus','CanalPlusFoot.fr':'foot','CanalPlusSport.fr':'sport','CanalPlusSport360.fr':'s360','CanalPlusPremierLeague.fr':'pl',
             'GolfPlus.fr':'golf','Eurosport1.fr':'euro1','Eurosport2.fr':'euro2', **{f'CanalPlusLive{i}.fr':f'live{i}' for i in range(1,19)},
             **{f'Eurosport360{i}.fr':f'e360_{i}' for i in range(1,9)}},
}

def norm(s): return re.sub(r'[^a-z0-9]+',' ',unicodedata.normalize('NFD',(s or '').lower()).encode('ascii','ignore').decode()).strip()
def pt(s):
    try: return D.datetime.strptime(s,'%Y%m%d%H%M%S %z').astimezone(UTC)
    except Exception: return None
def rx(p): return re.compile(p,re.I)

# ---------- lecture ----------
def charger(nom, cache):
    if cache:
        for f in (os.path.join(cache,nom+'.xml'),os.path.join(cache,nom+'.gz')):
            if os.path.exists(f): return open(f,'rb').read()
    u=SRC[nom][0]; der=None
    for v in ([u,u.replace('xmltv_fr.xml','xmltv.xml')] if nom=='xmltvfr' else [u]):  # adresse de secours : guide complet
        try: return urllib.request.urlopen(urllib.request.Request(v,headers={'User-Agent':'guide-sport-perso/1.0'}),timeout=180).read()
        except Exception as e: der=e
    raise der
def lire(data, nom):
    o=io.BytesIO(data)
    if data[:2]==b'\x1f\x8b': o=gzip.GzipFile(fileobj=o)
    m=MAP[nom]; out=[]
    for ev,e in ET.iterparse(o):
        if e.tag!='programme': continue
        c=m.get(e.get('channel'))
        if c:
            a,b=pt(e.get('start')),pt(e.get('stop'))
            if a and b and b>a:
                out.append(dict(c=c,a=a,b=b,t=(e.findtext('title') or '').strip(),x=(e.findtext('sub-title') or '').strip(),
                    d=re.sub(r'\s+',' ',e.findtext('desc') or '').strip(),cat=' '.join(k.text or '' for k in e.findall('category')),src=nom))
        e.clear()
    vus=set(); r=[]
    for p in sorted(out,key=lambda p:(p['c'],p['a'],p['b'])):
        if (p['c'],p['a']) in vus: continue
        vus.add((p['c'],p['a'])); r.append(p)
    return r

# ---------- Eurosport : anglais/serbe -> francais ----------
EN=[(r'ciklo-?kros','Cyclo-cross'),(r'biat(h)?lon','Biathlon'),(r'nordic combined|nordijska kombinacija','Combiné nordique'),(r'cross-country skiing','Ski de fond'),
 (r'alpine skiing','Ski alpin'),(r'ski jumping','Saut à ski'),(r'freestyle skiing','Ski freestyle'),(r'snoubord','Snowboard'),(r'figure skating','Patinage artistique'),
 (r'equestrian( sport)?','Équitation'),(r'mountain biking','VTT'),(r'sankanje|^luge','Luge'),(r'zimski ?sportovi|zimski sport','Sports d\'hiver'),(r'dizanje tegova','Haltérophilie'),
 (r'motor boat racing|powerboat racing','Motonautisme'),(r'endurance (auto racing|car race|car world championship)','Endurance auto'),(r'^cycling','Cyclisme'),
 (r'sailing( okeanom race)?','Voile'),(r'^shooting(?!:? sports)','Tir'),(r'fencing','Escrime'),(r'uci world tour','Cyclisme : UCI World Tour'),(r'akvabajk','Aquabike'),(r'trail running','Trail'),(r'touring cars','Tourisme auto'),
 (r'magazine - best of ao','Magazine : le meilleur de l\'Open d\'Australie'),(r'\bjumping\b','saut d\'obstacles'),
 (r'(fis )?world cup \(4 jumps\)','Tournée des 4 tremplins'),(r'(fis |ibsf |fil )?(women.s )?world cup( u\b)?','Coupe du monde'),
 (r'world championship','Championnat du monde'),(r'european champions league','Ligue des champions d\'Europe'),(r'giant slalom','slalom géant'),(r'\bslalom\b','slalom'),(r'parallel to slalom géant|paralel slalom','slalom parallèle'),(r'downhill','descente'),(r'super g\b','super-G'),
 (r',? ?race ([12])',r', manche \1'),(r'(grupni|group) start( by series)?','départ groupé'),(r'potera|pursuit','poursuite'),(r'single relay','relais simple'),(r'\brelay\b','relais'),
 (r'\bindividual\b','individuel'),(r'team sprint','sprint par équipes'),(r'\bteam\b','par équipes'),(r'\bmixed\b','mixte'),(r'qualification','qualifications'),(r'freestyle(?= |$|,)','libre'),(r'\bclassic\b','classique'),
 (r'season highlights|season overview|najava of the season|overview|\breview\b|highlights','les temps forts'),(r'free program','programme libre'),(r'short program','programme court'),(r'ice dance','danse sur glace'),(r'\bpairs\b','couples'),
 (r'\bday (\d)|\bdan (\d)',lambda m:'jour '+(m[1] or m[2])),(r'\(m/f\)','(H/F)'),(r'\((m|men)\)','(H)'),(r'\((w|women)\)','(F)'),(r'[:,-] men\b','(H)'),(r'[:,-] women\b','(F)'),(r'\bmen\b','hommes'),(r'\bwomen\b','femmes'),
 (r'\b(1/2 finals?|1 2 finals?|semi-?finals?)','demi-finales'),(r'\b(1/4 finals?|1 4 finals?|quarter[ -]finals?)','quarts de finale'),(r'round (\d)',r'tour \1'),(r'\bfinal\b','finale'),
 (r'scottish open(, home nations series)?','Open d\'Écosse'),(r'open severne irske|northern ireland open','Open d\'Irlande du Nord'),(r'open engleske|english open','Open d\'Angleterre'),(r'welsh open','Open du pays de Galles'),(r'british open','British Open'),(r'uk championship','Championnat du Royaume-Uni'),
 (r'shanghai masters','Masters de Shanghai'),(r'shenzhen open','Open de Shenzhen'),(r'international championship','Championnat international'),(r'ali karter','Ali Carter'),(r'mark vilijams','Mark Williams'),
 (r'gossau','Gosau'),(r'\blondon\b','Londres'),(r'\bmadrid\b : saut','Madrid : saut'),(r'\bleft\b(?= \()','Levi'),(r'cup - hand|monde - hand','Coupe du monde - Lillehammer'),(r'hohfilcen','Hochfilzen'),(r'anesi_? ',''),(r'holmenkolen','Holmenkollen'),(r'trondhajm','Trondheim'),(r'in?nzbruk|inzbruk','Innsbruck'),(r'bezanson','Besançon'),(r'glazgov','Glasgow'),(r'trofej','Trophée'),
 (r'grend? sle[mn]|gren slem','Grand Chelem'),(r'womenva','Genève'),(r'val torrens','Val Thorens'),(r'vistula','Wisla'),(r'le man\b','Le Mans'),(r'francophamp','Francorchamps'),(r'imole','Imola'),(r'rolan garos','Roland-Garros'),(r'singl\b','simple'),(r'kopenhagen','Copenhague'),
 (r'(\d+) hours( of)?',r'\1 Heures de'),(r'\brace\b','course'),(r'the match that changed (modern )?tennis','Le match qui a changé le tennis'),(r'tennis grand slam: ',''),(r'olympic games: home of the olympics: ','Jeux olympiques : '),(r'racing on the edge','Racing on the Edge (SailGP)')]
EN=[(rx(a),b) for a,b in EN]
def eurofr(t):
    for a,b in EN: t=a.sub(b,t)
    t=re.sub(r'(\w)\(',r'\1 (',t); t=re.sub(r'\s*:\s*',' : ',t); t=re.sub(r'\s+,',',',re.sub(r'\s+',' ',t)).strip(' ,-"')
    return t[:1].upper()+t[1:]

# ---------- sport ----------
SP=[('Football américain',r'football americain|\bnfl\b|ncaa football|super bowl'),('Rugby',r'rugby|top 14|pro d2|champions cup|challenge cup|six nations|tournoi des|raid des alizees x'),
 ('Basket',r'basket|\bnba\b|euroligue|\bncaa\b|gabby williams|wnba'),('Handball',r'\bhand\b|handball|starligue'),('Volley',r'volley|volstar'),('Hockey sur glace',r'hockey|\bnhl\b'),
 ('Tennis',r'tennis|\batp\b|\bwta\b|roland garros|wimbledon|united cup|court central|open d australie|effet retro|padel'),
 ('Golf',r'golf|\bpga\b|\bwtgl\b|\btgl\b|ryder|golfeur|rsm classic|ares x'),('Motonautisme',r'motonautisme|aquabike'),('Formule 1',r'\bf1\b|formula one|formule 1|lundi grand prix|antonelli|hadjar'),('Moto',r'moto ?gp|\bmoto\b|superbike|supercross|motocross|essais de presaison'),
 ('Sports auto',r'endurance auto|rallye?|\bwrc\b|24 heures|tourisme auto|indycar|\bnascar\b|sports mecaniques'),
 ('Cyclisme',r'cyclis|cyclo cross|tour de france|\bvtt\b|\buci\b|pogacar|darkfest|paris roubaix'),('Ski alpin',r'ski alpin|\b(descente|slalom|super g)\b.*\bfis\b'),('Biathlon',r'biathlon|\bibu\b'),('Saut à ski',r'saut a ski|\bhs ?\d{2,3}\b.*\bfis\b|4 tremplins'),('Ski de fond',r'ski de fond|skiathlon'),
 ('Sports d\'hiver',r'combine nordique|snowboard|ski freestyle|\bluge\b|sports d hiver|patinage|ski cross|bobsleigh'),('Snooker',r'snooker'),('Voile',r'voile|sail ?gp|\bares\b|vendee globe|route du rhum|transat|raid des alizees'),
 ('Équitation',r'equitation|global champions|\bchi de\b|equestre'),('Athlétisme et trail',r'athletisme|trail|marathon|gr20|triathlon|\bt100\b'),('Sports de combat',r'boxe|\bmma\b|\bufc\b|judo|escrime|kick|\bcatch\b|le coach|arts martiaux'),
 ('Football',r'foot(?!ball americain)|premier league|ligue des champions|ligue europa|ligue conference|ligue 2|bundesliga|super lig|coupe de (la )?(france|ligue)|coupe du monde de la fifa|coupe intercontinentale|championnat du portugal|efl|this is paris|made in england|giroud|ronaldo|olise|histoires? de (premier league|champions)|match of ze|boulleau|europe arena|city a travers|terrains d espoirs|coupe d allemagne|\bcan 20|multiligue|soccer|replay coupe du monde|grand zap coupe')]
SP=[(a,rx(b)) for a,b in SP]
def sport(p):
    if p['c']=='golf': return 'Golf'
    if re.search(r'sports quiz|[çc]a se passe|\bzap\b|sport ?50|^le jt',p['t'],re.I): return 'Omnisports'
    for z in (norm(p['t']+' '+p['x']+' '+p.get('comp','')),norm(p['cat']),norm(p['d']) if p['c']!='cplus' else ''):
        for n,r in SP:
            if z and r.search(z): return n
    return 'Omnisports'

# ---------- equipes ----------
ALIAS={'allemagne':'germany','etats unis':'usa','afrique du sud':'south africa','angleterre':'england','croatie':'croatia','belgique':'belgium','egypte':'egypt','cote d ivoire':'ivory coast','equateur':'ecuador','espagne':'spain',
 'pays bas':'netherlands','pay bas':'netherlands','maroc':'morocco','argentine':'argentina','autriche':'austria','cap vert':'cape verde','norvege':'norway','bresil':'brazil','japon':'japan','mexique':'mexico','bosnie herzegovine':'bosnia herzegovina',
 'coree du sud':'south korea','tchequie':'czech republic','republique tcheque':'czech republic','suisse':'switzerland','ecosse':'scotland','turquie':'turkey','australie':'australia','suede':'sweden','tunisie':'tunisia','nouvelle zelande':'new zealand','arabie saoudite':'saudi arabia',
 'algerie':'algeria','jordanie':'jordan','ouzbekistan':'uzbekistan','colombie':'colombia','rd congo':'dr congo','haiti':'haiti','irak':'iraq','perou':'peru','italie':'italy','pologne':'poland','senegal':'senegal','curacao':'curacao','ghana':'ghana','coree':'south korea',
 'fribourg':'freiburg','cologne':'koln','mayence':'mainz','breme':'bremen','werder breme':'werder bremen','francfort':'frankfurt','eintracht francfort':'eintracht frankfurt','augsbourg':'augsburg','hambourg':'hamburger','bayern munich':'bayern munchen','monchengladbach':'monchengladbach',
 'barcelone':'barcelona','fc barcelone':'barcelona','bruges':'club brugge','naples':'napoli','seville':'sevilla','marseille':'marseille','stade toulousain':'toulouse','benfica lisbonne':'benfica','sporting club portugal':'sporting','sporting clube de portugal':'sporting','sl benfica':'benfica','sporting braga':'braga','paris sg':'paris saint germain','leverkusen':'leverkusen','wolverhampton':'wolverhampton'}
STOP=set('fc afc cf sc ac as asm rc sl cd c d ud us ss ssc vfl vfb tsg sv spvgg club the de of la le les stade olympique united city town hotspur real racing sporting 1 04 05 07 09 93 91 63 clube football foot south north'.split())
def eq(n):
    n=norm(n); n=ALIAS.get(n,n)
    k={w for w in n.split() if w not in STOP and len(w)>2}
    return k or set(n.split())
def meme(a,b):
    a0,b0=norm(a),norm(b)
    if a0==b0: return True
    for x,y in (('united','city'),):
        if (x in a0 and y in b0) or (y in a0 and x in b0): return False
    if ('saint germain' in ALIAS.get(a0,a0)) != ('saint germain' in ALIAS.get(b0,b0)) and 'paris' in a0 and 'paris' in b0: return False
    x,y=eq(a),eq(b); i=x&y
    return bool(i) and (x<=y or y<=x or len(i)>1)
def surnom(a,b):
    """equipes US : seul le surnom compte (New York Jets n'est pas New York Giants)"""
    a,b=(norm(a).split() or ['?'])[-1],(norm(b).split() or ['!'])[-1]
    return a==b or (min(len(a),len(b))>=5 and (a.startswith(b) or b.startswith(a)))
def equipes(s):
    s=re.sub(r'^.*?journ[ée]e\s*:\s*|^.*?finale\s*:\s*','',s)
    for sep in (r' / ',r' vs\.? '):
        m=re.split(sep,s)
        if len(m)==2 and all(1<len(z.strip())<40 for z in m): return [z.strip(' .') for z in m]
    return None

COMPEN={'Portuguese Primeira Liga':'Championnat du Portugal','French Ligue 2':'Ligue 2','French Coupe de France':'Coupe de France','Coupe de France':'Coupe de France','German Bundesliga':'Bundesliga','German 2. Bundesliga':'Bundesliga 2',
 'Turkish Super Lig':'Süper Lig','English Carabao Cup':'Coupe de la Ligue anglaise','English League Championship':'EFL Championship','German Cup':"Coupe d'Allemagne"}
IDLE=rx(r"^(a venir|à venir|termin[ée]|programme (à venir|a venir|termin)|vivez en direct les|fin des programmes|beIN SPORTS, le plus grand|no match|end of programs|[àa] bient[ôo]t sur)")
DOC=rx(r"\bdoc\b|documentaire|odyss[ée]e|int[ée]rieur sport|le match qui a chang|anatomy of|racing on the edge|hall of fame|power of sports|unlock the power|endurance uncovered|diggers|serving sunshine|duh jedrenja|when the game speaks|afrique du sud : le rugby|pourquoi moi|passion sous pression|au-del[àa] des sommets|gardien ou rien|le graal|raid des aliz|beunited|bein story|les matchs de ma vie|terrains d'espoirs|XXI, le sport|entretien |portrait|a beautiful obsession|histoires? de (premier|champions)")
PROMO=rx(r"^(?!.*se passe).*\bsur (canal ?\+|bein|eurosport|golf ?\+)")  # "La Premier League sur Canal+" : habillage, pas un match
RES=rx(r"^sommaire|: divers\b|r[ée]sum[ée]|temps forts|meilleurs moments|best of|\bzap\b|retour sur|r[ée]tro\b|on board|[çc]a s'est pass[ée]|l'ann[ée]e .*20\d\d|replay coupe|le meilleur de|sport ?50|grand zap|condens[ée]")
MAG=rx(r"magazine|\bmag\b|mag\. |emission|[ée]mission|\bjt\b|avant-match|apr[èe]s-match|d[ée]brief|\bextra\b|canal (rugby club|sports quiz|rugby manager)|salon vip|a point|court central|made in england|this is paris|rugby pack|europe arena|le coach|jour de coupe|[çc]a se passe|sports show|cycling show|uci gala|tous en jeu|snl nfl|fractionn|trail 360|24h de boulleau|lundi grand prix|formula one, le mag|la clinique|inspecteur|jour de gloire|au micro")
COMP=rx(r"premier league|top 14|pro d2|champions cup|challenge cup|ligue des champions|ligue europa|ligue conf|bundesliga|ligue 2|s[üu]per lig|coupe d|championnat d|\bnba\b|\bnfl\b|\bnhl\b|\bncaa\b|euroligue|volstar|starligue|euro f|euro m|united cup|\batp|\bwta|open |masters|pga|dp world|grand prix|\bgp\b|efl|coupe intercont|jeux olymp|tournoi|wtgl|\btgl\b|qualifications|chi de|world tour|\bligue\b")
MULTI=rx(r"^(the )?multi(plex|ligue)|red ?zone")
US={'Basket':r'\bnba\b','Football américain':r'nfl|ncaa','Hockey sur glace':r'nhl'}
MOIS={'janv':1,'fevr':2,'mars':3,'avr':4,'mai':5,'juin':6,'juil':7,'aout':8,'sept':9,'oct':10,'nov':11,'dec':12}
# evenements reconnaissables a leur periode : hors periode = ancienne edition
PERIODE=[(rx(r'kitzb|wengen|adelboden|schladming'),(1,)),(rx(r'innsbruck \(h\) : hs|bischofshofen'),(1,)),(rx(r'roland-garros'),(5,6)),(rx(r'heures d.*le mans|24h'),(6,)),(rx(r'champions cup.*(demi|quart|finale)|challenge cup.*(demi|quart|finale)'),(4,5)),
 (rx(r"championnat du monde, sheffield"),(4,5)),(rx(r"sao paolo|imola|spa f|monza|fuji|barcelon.*course"),(4,5,6,7,9,10)),(rx(r'planica'),(3,4)),(rx(r"masters d'augusta"),(4,)),(rx(r'open britannique|evian'),(7,8)),(rx(r'ryder cup|solheim'),(9,)),(rx(r'pga championship|uspga'),(5,)),(rx(r'players championship'),(3,)),(rx(r'coupe du monde.*(16e|8e|groupe [a-l]\b|quart|demi)'),(6,7))]
GEN=rx(r"^(diffusion d'un match|retransmission d'un match|courses cyclistes|a d[ée]couvrir les plus belles|a suivre des matchs|suivez les rencontres|canal\+, diffuseur|profitez des)")

def preparer(p):
    """nettoie titre / competition / equipes"""
    t,x=p['t'],p['x']; p['orig']=p['t']; p['sur_direct']=False
    p['d']=re.sub(r'\s*…$','…',p['d'])
    if p['c'] in('euro1','euro2') and p['src']=='eurosport':
        t=eurofr(t); x=''
        m=re.match(r'^([^:]{3,28}?)(?: : | - )(.+)$',t)
        p['comp']=m[1] if m and not RES.search(t[:20]) else ''
        p['cat']=''
    p['eq']=None
    if p['src']=='bein':
        m=re.match(r'^(.+?) at (.+)$',t)
        if m and 'live on' in x:
            p['eq']=[m[2].strip(),m[1].strip()]; c=x.split(', live on')[0]; p['comp']=COMPEN.get(c,c); p['sur_direct']=True
            t=' / '.join(p['eq']); x=p['comp']; p['cat']='Football'; p['d']=''
        elif ' | ' in t:
            c,m2=t.split(' | ',1); p['comp']=re.sub(r'^[^:]+: ','',c); p['cat']+=' '+c; j=re.match(r'^(.*?(?:journ[ée]e|finale))\s*:\s*',m2)
            p['eq']=equipes(m2); t=' / '.join(p['eq']) if p['eq'] else m2; x=p['comp']+(' · '+j[1].strip() if j else '')
        elif ' : ' in t and not MAG.search(t):
            p['cat']+=' '+t; p['comp']=re.sub(r'^[^:]+: ','',t); e=None
            for part in re.split(r'\.\s+|\.$',x):
                if equipes(part): e=equipes(part); break
            if e: p['eq']=e; t=' / '.join(e); x=p['comp']
            else: t=t; x=x
        elif equipes(t):
            p['eq']=equipes(t); p['cat']+=' '+x; b=[z for z in re.split(r'\.\s*',x) if z]; x=' · '.join(b[1:] or b); p['comp']=b[1] if len(b)>1 else ''
    if p['src'] in('france','xmltvfr') and p['c'] not in('euro1','euro2') and not p['eq'] and ' : ' in t and not MAG.search(t):
        p['cat']+=' '+t; p['comp']=re.sub(r'^[^:]+: ','',t.split(' | ')[0])
        e=equipes(t.split(' | ',1)[1]) if ' | ' in t else next((e for e in map(equipes,re.split(r'\.\s+|\.$',x)) if e),None)
        if e: p['eq']=e; t=' / '.join(e); x=p['comp']
    if p['eq'] is None and p['c'] not in('euro1','euro2'):
        m=re.sub(r'^.*? - (?=.* / )','',t) if ' / ' in t else t
        p['eq']=equipes(m)
    if p['src']=='canal' and x: x=re.sub(r"(?<=[ '])(Au|À|A|De|Du|Des|Le|La|Les|L'|D'|Et|En|Pour|Sur|Aux|Par)(?=\b)",lambda m:m[0].lower(),x); x=re.sub(r'(\d+e) Journée',r'· \1 journée',x); x=x.replace(' - ·',' ·').replace('- ·','·')
    x=re.sub(r' - (\d+e journée)',r' · \1',x).strip(' ·')
    if p['eq'] is None and p['src'] in('bein','france') and ' : ' in t and p.get('comp') and not MAG.search(t): p['seul']=1
    p['t'],p['x']=t,x; p.setdefault('comp',''); p['sp']=sport(p)
    if GEN.search(p['d']) : p['d']=''

def genre(p):
    z=p['t']+' '+p['x']; brut=p['orig']+' '+p['x']
    dur=(p['b']-p['a']).total_seconds()/60
    if IDLE.search(p['orig']): return 'attente'
    if p['sur_direct']: return 'match'
    if PROMO.search(p['orig']) and not p['eq']: return 'resume'
    if p['c']=='cplus':
        if MULTI.search(p['t']) or (p['eq'] and COMP.search(z)) : return 'match'
        if re.search(r"doc\. sport|sport|f1|top 14|premier league|ligue des champions|rugby club|moto ?gp",z,re.I) and not re.search(r'film|s[ée]rie|t[ée]l[ée]film',p['x'],re.I): pass
        else: return 'hors'
    if p['c'].startswith('euro') and re.match(r"^[A-Z][\w'’-]+ [A-Z][\w'’-]+ - [A-Z][\w'’-]+ [A-Z][\w'’-]+$",p['t']): return 'match'
    if MULTI.search(p['t']): return 'match'
    if RES.search(z): return 'resume'
    if DOC.search(z) or 'Documentaire' in p['cat']: return 'doc'
    if p['eq'] and dur>=45: return 'match'
    if p['eq']: return 'resume'
    if MAG.search(brut) or 'Magazine' in p['cat']: return 'mag'
    if p['src']=='bein' and 'Other' in p['cat']: return 'mag'
    if p['c'] in('euro1','euro2') and dur>=20 and p['sp']!='Omnisports': return 'match'
    if COMP.search(z+' '+p['cat']) and dur>=45: return 'match'
    if re.search('documentaire',p['d'],re.I): return 'doc'
    return 'mag'

def cle(p,g):
    if g=='match' and p['eq']: return None  # comparaison par equipes
    k=norm(p['orig'] if p['src']=='eurosport' else p['t'])
    if p['src']=='eurosport':
        k=re.sub(r'\b(fis|the|of|men|women|m|w|m f)\b',lambda m:{'men':'m','women':'w'}.get(m[0],'' if m[0] in('fis','the','of') else m[0]),k); k=re.sub(r'\s+',' ',k)
        return k
    if p['x'] and not re.search('Doc. Sport|Mag. ',p['x']): k+='|'+norm(p['x'])
    elif g=='doc': pass
    elif g=='match' and p['d'] and len(p['d'])>30: k+='|'+norm(p['d'])[:50]
    elif g!='doc' and not re.search(r'20\d\d',k): return ''
    return k
def dateemission(p):
    m=re.search(r'du (\d{1,2}) ([a-z]+)\.? (20\d\d)',norm(p['x']).replace('emission ',''))
    if m:
        for k,v in MOIS.items():
            if m[2].startswith(k):
                try: return D.date(int(m[3]),v,int(m[1]))
                except ValueError: return None

NATIONS={k:v for k,v in ALIAS.items() if v.split()[0] in 'germany usa south england croatia belgium egypt ivory ecuador spain netherlands morocco argentina austria cape norway brazil japan mexico bosnia czech switzerland scotland turkey australia sweden tunisia new saudi algeria jordan uzbekistan colombia dr haiti iraq peru italy poland senegal curacao ghana'.split()}
NATIONS.update({n:n for n in ('france','portugal','canada','uruguay','paraguay','iran','qatar','panama')})
PEUPLES={'portug':'portugal','colombi':'colombia','espagn':'spain','roja':'spain','argentin':'argentina','norv':'norway','bresil':'brazil','belg':'belgium','diables rouges':'belgium','croat':'croatia','maroc':'morocco','suisse':'switzerland','algeri':'algeria','autrich':'austria','japon':'japan','senegal':'senegal','irak':'iraq','three lions':'england','anglais':'england','angleterre':'england','ghan':'ghana','egypt':'egypt','urugua':'uruguay','equator':'ecuador','mexi':'mexico','ecoss':'scotland','bleus':'france','equipe de france':'france','republique democratique du congo':'dr congo','usa':'usa','etats unis':'usa','australi':'australia','iran':'iran','paragua':'paraguay','suedois':'sweden','suede':'sweden','turc':'turkey','turquie':'turkey','tunisi':'tunisia','qatar':'qatar','panam':'panama','haiti':'haiti'}
FR={'germany':'Allemagne','usa':'États-Unis','south africa':'Afrique du Sud','england':'Angleterre','croatia':'Croatie','belgium':'Belgique','egypt':'Égypte','ivory coast':"Côte d'Ivoire",'ecuador':'Équateur','spain':'Espagne','netherlands':'Pays-Bas','morocco':'Maroc','argentina':'Argentine','austria':'Autriche','cape verde':'Cap-Vert','norway':'Norvège','brazil':'Brésil','japan':'Japon','mexico':'Mexique','south korea':'Corée du Sud','switzerland':'Suisse','scotland':'Écosse','turkey':'Turquie','australia':'Australie','sweden':'Suède','tunisia':'Tunisie','algeria':'Algérie','colombia':'Colombie','dr congo':'RD Congo','haiti':'Haïti','iraq':'Irak','senegal':'Sénégal','ghana':'Ghana'}
def deviner(p,h,cal):
    """titre sans affiche : retrouve le match grace a la description"""
    if p['eq'] or p['src'] not in('bein','france') or (p['b']-p['a'])<D.timedelta(minutes=75): return
    lig=ligue(p)
    if lig in('nfl','nba','nhl'):
        w=set(norm(p['d']).split()); nom=lambda q:norm(q).split()[-1]
        c=[m for m in cal if m[4]==lig and D.timedelta(days=-1)<p['a']-m[2]<D.timedelta(days=12) and nom(m[0]) in w and nom(m[1]) in w]
        if not c:  # un seul match de la ligue commence a cette heure : c'est lui
            c=[m for m in cal if m[4]==lig and -5<=(m[2]-p['a']).total_seconds()/60<=35]
        if len({(m[0],m[1]) for m in c})==1:
            p['eq']=list(c[0][:2]); p['x']=p['comp'] or re.sub(r'^[^:]+: ','',p['t']); p['cat']+=' '+p['t']; p['t']=' / '.join(p['eq'])
        return
    if not p['d']: return
    z=' '+norm(p['d'])+' '; tz=norm(p['t']+' '+p['x'])
    if 'coupe du monde' in tz and p['sp']=='Football':
        n=[k for k in NATIONS if f' {k} ' in z]; n=sorted({NATIONS[k]:k for k in n}.values(),key=lambda k:z.index(f' {k} '))
        n+=[v for q,v in PEUPLES.items() if re.search(r'\b'+q,z)]
        r=[m for m in cal if m[4]=='wc' and any(meme(m[0],k) for k in n) and any(meme(m[1],k) for k in n)]
        if len(r)==1:
            inv={norm(v):k for k,v in NATIONS.items()}; g=lambda q:next((k for k in n if meme(q,k)),q).title().replace('Algerie','Algérie').replace('Bresil','Brésil').replace('Cote','Côte').replace('Curacao','Curaçao').replace('Ecosse','Écosse').replace('Egypte','Égypte').replace('Senegal','Sénégal').replace('Norvege','Norvège').replace('Coree','Corée').replace('Suede','Suède').replace('Haiti','Haïti').replace('Ouzbekistan','Ouzbékistan').replace('Nouvelle Zelande','Nouvelle-Zélande').replace(' D ',' d\'').replace(' Du ',' du ')
            p['eq']=[FR.get(norm(q)) or g(q) for q in r[0][:2]]
    else:
        c=[r for r in h.m if r[0]==p['sp'] and p['a']-D.datetime.fromisoformat(r[3])<D.timedelta(days=21) and D.datetime.fromisoformat(r[3])<=p['a'] and all((f' {norm(q)} ' in z) for q in r[1:3])]
        if not c and not re.search(r'\b(nba|nfl|nhl|ncaa)\b',tz):  # nom partiel (« Olimpia », « ASVEL ») : une seule affiche recente doit correspondre
            w=set(z.split()); c=[r for r in h.m if r[0]==p['sp'] and D.timedelta(0)<=p['a']-D.datetime.fromisoformat(r[3])<D.timedelta(days=21) and all(eq(q)&w for q in r[1:3])]
        if len(c)==1: p['eq']=list(c[0][1:3])
    if p['eq']: p['x']=p['comp'] or re.sub(r'^[^:]+: ','',p['t']); p['cat']+=' '+p['t']; p['t']=' / '.join(p['eq'])

class Hist:
    """premieres diffusions reperees : cle -> [iso, chaine, direct] ; matchs : [sport, eq1, eq2, iso, chaine, direct]"""
    def __init__(s,o):
        s.k=o.get('k',{}); s.m=o.get('m',[]); s.debut=o.get('debut')
        if o.get('v',1)<2:  # anciennes regles : ces chaines etaient classees trop vite en direct
            for v in s.k.values():
                if v[1] in('golf','pl'): v[2]=0
            for m in s.m:
                if m[4]=='golf': m[5]=0
    def json(s): return dict(v=2,debut=s.debut,k=s.k,m=s.m)
    def match(s,p):
        us=bool(p['sp'] in US and re.search(US[p['sp']],norm(p['t']+' '+p['x']+' '+p['cat']))); best=None
        for r in s.m:
            if r[0]!=p['sp']: continue
            d=D.datetime.fromisoformat(r[3])
            if d>p['a'] or (us and p['a']-d>D.timedelta(days=9)): continue
            e=p['eq']
            if ((surnom(r[1],e[0]) and surnom(r[2],e[1])) or (surnom(r[1],e[1]) and surnom(r[2],e[0]))) if us else (meme(r[1],e[0]) and meme(r[2],e[1])):
                if best is None or d<best[0]: best=(d,r)
        return best and best[1]
    def ajoute(s,p,g,direct):
        iso=p['a'].isoformat(timespec='minutes'); s.debut=min(s.debut or iso,iso)
        if g=='match' and p['eq']:
            if not s.match(p): s.m.append([p['sp'],*p['eq'],iso,p['c'],int(direct)])
        else:
            k=cle(p,g)
            if k and (k not in s.k or s.k[k][0]>iso): s.k[k]=[iso,p['c'],int(direct)]
    def avant(s,p,g):
        if g=='match' and p['eq']: r=s.match(p); return r and r[3:6]
        k=cle(p,g); r=s.k.get(k) if k else None
        if k and p['src']=='eurosport' and 'final' in k:
            for q,v in s.k.items():
                if 'final' in q and k.startswith(q) and (r is None or v[0]<r[0]): r=v
        return r if r and D.datetime.fromisoformat(r[0])<=p['a'] else None
    def elague(s,now):
        lim=(now-D.timedelta(days=240)).isoformat()
        s.k={k:v for k,v in s.k.items() if v[0]>lim}; s.m=[r for r in s.m if r[3]>lim]

def calendrier(now,cache):
    y=now.year if now.month>=7 else now.year-1; s=f'{y}-{(y+1)%100:02d}'; out=[]; ok=0
    for u,tz in CAL:
        try:
            u=u.format(s=s); f=cache and os.path.join(cache,'cal_'+re.sub(r'\W','_',u[-24:]))
            if f and os.path.exists(f): j=json.load(open(f))
            else:
                b=urllib.request.urlopen(u,timeout=60).read(); j=json.loads(b)
                if f: open(f,'wb').write(b)
            for m in j['matches']:
                t=m.get('time') or ''; z=re.match(r'(\d+):(\d+)(?: UTC([+-]\d+))?',t); d=D.datetime.fromisoformat(m['date'])
                if z:
                    d=d.replace(hour=int(z[1]),minute=int(z[2]),tzinfo=ZoneInfo(tz) if tz else D.timezone(D.timedelta(hours=int(z[3] or 0))))
                    nt=lambda q: q if isinstance(q,str) else q.get('name','')
                    out.append((nt(m['team1']),nt(m['team2']),d.astimezone(UTC),bool(m.get('score')),'wc' if tz is None else tz,False))
            ok+=1
        except Exception as e: print('calendrier indisponible',u,repr(e)[:80],file=sys.stderr)
    def lire_url(u,nom):
        f=cache and os.path.join(cache,nom)
        if f and os.path.exists(f): return open(f,'rb').read()
        return urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'guide-sport-perso/1.0'}),timeout=40).read()
    lus=[]
    try:
        for m in csv.DictReader(io.StringIO(lire_url(NFL_CSV,'cal_nfl.csv').decode('utf8'))):
            if m['season']!=str(y) or not m['gametime']: continue
            d=D.datetime.fromisoformat(m['gameday']+'T'+m['gametime']).replace(tzinfo=ZoneInfo('America/New_York')).astimezone(UTC)
            out.append((NFL.get(m['home_team'],m['home_team']),NFL.get(m['away_team'],m['away_team']),d,bool(m['home_score']),'nfl',True))
        lus.append('nfl')
    except Exception as e: print('calendrier indisponible nfl',repr(e)[:80],file=sys.stderr)
    echecs=0
    for lig,(chemin,passe) in ESPN.items():
        if echecs>=4: print('ESPN ne repond pas, arret des demandes',file=sys.stderr); break
        d=(now-D.timedelta(days=passe)).date().replace(day=1); fin=(now+D.timedelta(days=9)).date(); mois=[]
        while d<=fin: mois.append(d.strftime('%Y%m')); d=(d+D.timedelta(days=32)).replace(day=1)
        n=0; err=None
        for mm in mois:
            try: evs=json.loads(lire_url(ESPN_URL.format(chemin,mm),'cal_espn_'+lig.replace('/','_')+'_'+mm+'.json')).get('events') or []
            except Exception as e:
                err=repr(e)[:60]
                try: err+=' '+e.read(120).decode('utf8','ignore')
                except Exception: pass
                continue
            for ev in evs:
                try:
                    st=((ev.get('status') or {}).get('type') or {}); q={c.get('homeAway'):c.get('team') or {} for c in ((ev.get('competitions') or [{}])[0].get('competitors') or [])}
                    if st.get('name') in('STATUS_POSTPONED','STATUS_CANCELED','STATUS_ABANDONED') or not('home' in q and 'away' in q): continue
                    out.append((q['home'].get('displayName',''),q['away'].get('displayName',''),D.datetime.fromisoformat(ev['date'].replace('Z','+00:00')).astimezone(UTC),bool(st.get('completed')),lig,True)); n+=1
                except Exception: continue
        if n: lus.append(f'{lig} {n}'); echecs=0
        elif err: echecs+=1
        if err: print('calendrier incomplet espn',lig,err,file=sys.stderr)
    print('calendriers lus :',', '.join(lus) or 'aucun','|',len(out),'matchs',file=sys.stderr)
    return out
def ligue(p):
    z=norm(p['t']+' '+p['x']+' '+p['comp']+' '+p['cat']); s=p['sp']
    if s=='Football américain': return 'nfl' if 'nfl' in z else None
    if s=='Basket': return 'nba' if re.search(r'\bnba\b',z) else None
    if s=='Hockey sur glace': return 'nhl' if 'nhl' in z else None
    if s=='Rugby': return 'top14' if 'top 14' in z else 'rchamp' if 'champions cup' in z else 'rchal' if 'challenge cup' in z else None
    if s!='Football': return None
    for k,v in (('coupe du monde','wc'),('coupe de france','fra.coupe'),('coupe de la ligue anglaise','eng.lc'),('coupe d allemagne','ger.cup'),('premier league','Europe/London'),('bundesliga 2','ger.2'),('bundesliga','Europe/Berlin'),
                ('portugal','Europe/Lisbon'),('ligue 2','fra.2'),('super lig','tur.1'),('ligue des champions','uefa.cl'),('ligue europa','uefa.el'),('ligue conference','uefa.ecl'),('efl championship','eng.2')):
        if k in z: return v
def officiel(p,cal):
    """match du calendrier correspondant : celui qui commence a cette heure, sinon le dernier deja commence"""
    if not p['eq']: return None
    lig=ligue(p); e=p['eq']
    if not lig: return None
    us=lig in('nfl','nba','nhl')
    if us: r=[m for m in cal if m[4]==lig and ((surnom(m[0],e[0]) and surnom(m[1],e[1])) or (surnom(m[0],e[1]) and surnom(m[1],e[0])))]
    else:  r=[m for m in cal if m[4]==lig and meme(m[0],e[0]) and meme(m[1],e[1])]
    tot=p['a']+D.timedelta(minutes=80); r=[m for m in r if m[2]<=tot]
    if us: r=[m for m in r if p['a']-m[2]<D.timedelta(days=14)]
    return max(r,key=lambda m:(m[2],m[5])) if r else None

def classer(p,g,h,cal):
    """-> (etat, sur, date_origine, nature_date) ; etat: direct/redif/inconnu"""
    loc=p['a'].astimezone(PARIS); hh=loc.hour+loc.minute/60; z=p['t']+' '+p['x']+' '+p['comp']
    prev=h.avant(p,g); de=dateemission(p)
    if g!='match':
        if de:
            if de<loc.date(): return 'redif',1,de.isoformat(),'emission'
            return 'inedit',1,None,None
        if prev and not re.search(r'canal rugby club|d[ée]brief|avant-match|apr[èe]s-match',p['t'],re.I):
            d=D.datetime.fromisoformat(prev[0])
            if p['a']-d>D.timedelta(minutes=30): return 'redif',1,d.astimezone(PARIS).date().isoformat(),'diffusion'
        return '',0,None,None
    if p['sur_direct']: return 'direct',1,None,None
    if p['sp']=='Football' and 'coupe du monde' in norm(z) and 'masculine' not in norm(z) and loc.month not in(6,7) and loc.year in(2026,2027) and not officiel(p,cal): return 'redif',1,None,'mondial'
    o=officiel(p,cal)
    if o:
        ec=(p['a']-o[2]).total_seconds()/60
        if -80<=ec<=25: return 'direct',1,None,None
        if ec>90 and (o[3] or prev or o[5]): return 'redif',1,o[2].astimezone(PARIS).date().isoformat(),'match'
    if p['c'].startswith(('live','e360')): return 'direct',1,None,None
    if MULTI.search(p['orig']) and 'premier league' in norm(z):
        return ('direct',1,None,None) if any(m[4]=='Europe/London' and abs((p['a']-m[2]).total_seconds())<=2100 for m in cal) else ('redif',0,None,None)
    if prev:
        d=D.datetime.fromisoformat(prev[0])
        if p['a']-d>D.timedelta(minutes=45):
            return 'redif',1,d.astimezone(PARIS).date().isoformat(),'direct' if prev[2] else 'diffusion'
        if prev[2]: return 'direct',int(prev[1]!=p['c']),None,None
    for r,ms in PERIODE:
        if r.search(z) and loc.month not in ms: return 'redif',0,None,'ancienne'
    if p['sp']=='Golf':
        n=norm(z); t=re.search(r'\b([1-4])(?:er|e) tour|\bjour ([1-4])\b',n)
        if re.search(r'\d(er|e) et \d(er|e) (tour|partie)',n): return 'redif',0,None,None
        if t:  # un tournoi se joue du jeudi (1er tour) au dimanche (4e tour)
            j=int(t[1] or t[2])+2
            return ('direct' if loc.weekday()==j or (loc.hour<5 and loc.weekday()==(j+1)%7) else 'redif'),0,None,None
        if p['c']=='golf': return 'inconnu',0,None,None
    if p['c'] in('cplus','foot','sport','s360','pl','golf'):
        if not p['eq'] and p['src'] in('france','xmltvfr'): return ('redif' if loc.minute%5 or hh<12 else 'inconnu'),0,None,None
        if loc.minute%5: return 'redif',0,None,None
        return ('direct',0,None,None) if hh>=9 or hh<2 else ('redif',0,None,None)
    if MULTI.search(p['t']): return 'direct',0,None,None
    if p['sp'] in US and re.search(US[p['sp']],norm(z+' '+p['cat'])):
        if 5<=hh<18: return 'redif',0,None,None
        if not p['eq'] and 18<=hh<24 and loc.weekday()<5: return 'inconnu',0,None,None
        return 'direct',0,None,None
    if p['c'].startswith('euro'):
        if p['src']!='eurosport': return 'inconnu',0,None,None
        if p['sp']=='Snooker' and re.search(r'finale.*[a-z]{3,} [a-z]+ (-|v) [a-z]+',z,re.I): return 'redif',0,None,None
        if p['sp'] in("Ski alpin","Biathlon","Saut à ski","Ski de fond","Sports d'hiver") and loc.month not in(10,11,12,1,2,3,4): return 'redif',0,None,None
        if 5.5<=hh<=23.5 or p['sp']=='Golf': return 'direct',0,None,None
        return 'redif',0,None,None
    if 10.9<=hh<23.2 or re.search('United Cup|Tennis',z): return ('direct' if p['eq'] or p['src']!='bein' or hh>=17 else 'inconnu'),0,None,None
    return 'redif',0,None,None

def traiter(progs,h,cal):
    """ordre chronologique ; a debut egal, chaines Live d'abord"""
    out=[]; e360=[]
    for p in progs:
        if p['c'].startswith('e360'): q=dict(p); preparer(q); e360+=[q] if genre(q)=='match' else []
    for p in sorted(progs,key=lambda p:(p['a'],not p['c'].startswith('live'),p['c'])):
        preparer(p); g=genre(p)
        if g=='match': deviner(p,h,cal)
        if g in('attente','hors'): out.append((p,g,('',0,None,None))); continue
        r=classer(p,g,h,cal)
        # Eurosport 1/2 a plusieurs jours : direct si Eurosport 360 montre le meme sport au meme moment
        if r[0]=='inconnu' and p['c'].startswith('euro') and any(q['sp']==p['sp'] and abs(q['a']-p['a'])<=D.timedelta(minutes=20) for q in e360): r=('direct',0,None,None)
        out.append((p,g,r))
        o=officiel(p,cal) if g=='match' else None
        if r[3]!='match' and not (p['c'].startswith('euro') and p['src']!='eurosport' and g=='match'): h.ajoute(p,g,r[0]=='direct')
    return out

def fusion(sources):
    """sources dans l'ordre de priorite : une source suivante ne complete que les trous"""
    par=collections.defaultdict(list)
    for progs in sources:
        g=collections.defaultdict(list)
        for p in progs: g[p['c']].append(p)
        for c,l in g.items():
            deja=[(q['a'],q['b']) for q in par[c]]
            for p in l:
                q=next((q for q in par[c] if q['a']==p['a']),None)
                if q:
                    if len(p['d'])>len(q['d']) and q['src']=='canal': q['d']=p['d']
                    if q['src']=='canal' and p['cat']: q['cat']+=' '+p['cat']
                elif all(p['b']<=a or p['a']>=b for a,b in deja): par[c].append(p)
    return [p for l in par.values() for p in l]

# ---------- presentation : titre = l'evenement ; ligne du dessous = sport, competition, phase ----------
DISC={norm(x) for x in 'football|foot|rugby|basket-ball|basket|handball|volley-ball|volley|tennis|golf|golf+|hockey sur glace|football américain|formule 1|moto gp|moto|snooker|cyclisme|cyclo-cross|vtt|ski alpin|ski de fond|ski freestyle|saut à ski|combiné nordique|biathlon|snowboard|luge|patinage artistique|sports d\'hiver|équitation|voile|triathlon|athlétisme|trail|marathon|boxe|escrime|tir|haltérophilie|motonautisme|aquabike|endurance auto|tourisme auto|rallye|rallye-raid|automobilisme|natation|judo|multisports|ski|sport|divers|magazine|padel|squash|bobsleigh|skeleton|curling|omnisports'.split('|')}
CPT=re.compile(r"^(coupe du monde(?: féminine| masculine)?(?: fis| uci| ibu)?|tournée des 4 tremplins|superprestige|x2o badkamers trofee|hg cross|trophée(?= [A-Z])|coupe d'europe|championnats? du monde|championnats? d'europe|grand prix|grand chelem|pga tour|global champions league|ligue des champions d'europe|t100[^:,-]*|pto tour)(?=$|[\s,:–|-])(.*)$",re.I)
def maj1(t): return t if t.startswith('beIN') else t[:1].upper()+t[1:]
EQUIPE={'Football','Rugby','Basket','Handball','Volley','Hockey sur glace','Football américain'}
def epreuve(t):
    """Gosau (F) : slalom géant, manche 2 / Gosau | Slalom géant (F), 2e manche -> Gosau : slalom géant, manche 2 (F)"""
    t=re.sub(r'\s*\|\s*',' : ',t); t=re.sub(r'\b(\d)(?:re|er|e|ère) manche\b',r'manche \1',t,flags=re.I)
    m=re.search(r'\s*\((H|F|H/F|F/H)\)',t)
    if m: t=t[:m.start()]+t[m.end():]
    t=re.sub(r'\s*[,:-]?\s*\bmanche (\d)',r', manche \1',t); t=re.sub(r'\s+([,:])',lambda z:(' ' if z[1]==':' else '')+z[1],t)
    t=re.sub(r' : (Slalom|Descente|Super|Sprint|Relais|Poursuite|Individuel|Course|Finale|Demi|Quart|Départ|Qualif)',lambda z:' : '+z[1].lower(),t)
    t=re.sub(r'\s+',' ',t).strip(' ,:-–')
    return t+(f' ({m[1]})' if m else '')
def presenter(p,g):
    t,x,sup=p['t'],p['x'],[]
    x=re.sub(r"\b[EÉ]mission du \d.*$|^(Doc|Mag)\.\s.*$",'',x,flags=re.I).strip(' ·')
    if p.get('seul') and not p['eq'] and g=='match' and p['sp'] in EQUIPE: return 'Affiche non précisée',p['comp']
    t=re.sub(r' vs\.? ',' / ',t) if p['eq'] else t
    if p['eq'] and ' / ' in t:
        a=t.split(' / ')[0]
        if ' : ' in a: z=a.rsplit(' : ',1)[0]; sup.append(z.strip()); t=t[len(z)+3:]
        elif ' - ' in a: sup.append(a.rsplit(' - ',1)[0]); t=t[len(a.rsplit(' - ',1)[0])+3:]
    elif g!='hors':
        m=re.match(r'^([^:|]{2,24}?)\s*(?: : | - | \| )(.+)$',t)
        if m and norm(m[1]) in DISC:
            t=m[2]
            if norm(m[1]) not in('magazine','divers','sport','ski',norm(p['sp'])) : sup.append(m[1])
            if norm(t)=='divers' and x: t,x=x,''
        m=CPT.match(t)
        if m and g=='match':
            reste=re.sub(r'^[\s,:–|-]*(?:à |aux |au |de )?','',m[2])
            sup.append(maj1(m[1])); t=reste or ''
        if g=='match':
            m=re.match(r"^(.*?)\s*:\s*((?:demi-|quarts de )?finales?|tour \d)\s*[,:]\s*(.+? (?:-|v) .+)$",t)  # tournoi : finale : joueur - joueur
            if m: sup+= [m[1],m[2]]; t=re.sub(r' (-|v) ',' / ',m[3],count=1)
            elif re.match(r"^[A-Z][\w'’-]+ [A-Z][\w'’-]+ - [A-Z][\w'’-]+ [A-Z][\w'’-]+$",t): t=t.replace(' - ',' / ')
            else: t=epreuve(t)
        if not t: t=sup.pop() if sup else p['t']
        t=re.sub(r'\s*\|\s*',' : ',t)
    m=re.match(r'^(.{2,25}?) - (.+ / .+)$',t)
    if m: sup.append(m[1]); t=m[2]
    vu={norm(p['sp']),norm(t)}|({'ski'} if 'ski' in norm(p['sp']) else set()); out=[]
    parts=[re.sub(r'^((?:coupe|championnats?) du monde) (?:FIS|UCI|IBU)$',r'\1',re.sub(r'^w?tgl$',lambda k:k[0].upper(),z.strip(' .'),flags=re.I),flags=re.I) for z in sup+re.split(r'\s+·\s+|\.\s+(?!\d{4})|\.$',x)]
    parts.sort(key=lambda z:bool(re.match(r'(\d|finale|demi|quart|huiti|barrage|groupe|tour principal|saison r|match)',norm(z))))  # la competition avant la phase
    for z in parts:
        n=norm(z)
        if not n or n in vu or n in DISC-{norm(q) for q in sup}: continue
        if any(n==norm(o) or (n in norm(o)) for o in out): continue
        vu.add(n); out.append(maj1(z) if not out else z)
    return maj1(t),' · '.join(out)

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--hist'); ap.add_argument('--out',default='.'); ap.add_argument('--cache'); ap.add_argument('--now'); ap.add_argument('--sans-resume',action='store_true',help='ne pas republier les textes de presentation'); A=ap.parse_args()
    now=D.datetime.fromisoformat(A.now) if A.now else D.datetime.now(UTC)
    h=Hist(json.load(open(A.hist)) if A.hist and os.path.exists(A.hist) else {})
    lus={}; etat={}
    for n,(u,obl) in SRC.items():
        try: lus[n]=lire(charger(n,A.cache),n); etat[n]=len(lus[n]); assert lus[n] or not obl
        except Exception as e:
            etat[n]=0; print('source indisponible',n,repr(e)[:120],file=sys.stderr); lus.setdefault(n,[])
    if not etat['canal'] and not etat['bein']: sys.exit('ECHEC : aucune source principale lisible, ne rien publier')
    hier=D.datetime.combine(now.astimezone(PARIS).date()-D.timedelta(days=1),D.time(0),PARIS)
    progs=[p for p in fusion([lus[n] for n in('canal','bein','eurosport','xmltvfr','france')]) if p['b']>hier]
    res=traiter(progs,h,calendrier(now,A.cache)); h.elague(now)
    lignes=[]; fin={}
    for p,g,(k,sur,o,nat) in res:
        fin[p['c']]=max(fin.get(p['c'],''),p['b'].isoformat(timespec='minutes'))
        if g=='hors' or k=='inconnu': continue  # seuls le sport et les statuts assez surs sont publies
        r=dict(c=p['c'],s=int(p['a'].timestamp()//60),e=int(p['b'].timestamp()//60),g=g)
        if g!='attente':
            r['t'],px=presenter(p,g)
            if g=='match' and p.get('seul') and not p['eq']: r['v']=1
            if px: r['x']=px[:140]
            if g!='hors': r['sp']=p['sp']
            if p['d'] and g!='hors' and not A.sans_resume: r['d']=p['d'][:220]+('…' if len(p['d'])>220 else '')
            if k: r['k']=k
            if sur: r['q']=1
            if o: r['o']=o
            if nat: r['n']=nat
        lignes.append(r)
    ch=[dict(id=a,nom=b,grp=c,fin=fin.get(a)) for a,b,c in CH]
    os.makedirs(A.out,exist_ok=True)
    meta=dict(maj=now.isoformat(timespec='minutes'),sources=etat,histo=h.debut,chaines=ch)
    with open(os.path.join(A.out,'guide.json'),'w',encoding='utf8') as f:
        f.write('[\n'+',\n'.join(json.dumps(z,ensure_ascii=False,separators=(',',':')) for z in [meta]+lignes)+'\n]\n')
    # les diffusions annoncees sont gardees aussi : entre deux mises a jour espacees, elles servent a dater les rediffusions
    hj=h.json()
    with open(os.path.join(A.out,'historique.json'),'w',encoding='utf8') as f: json.dump(hj,f,ensure_ascii=False,separators=(',',':'))
    c=collections.Counter((g,r[0]) for _,g,r in res)
    print(json.dumps(dict(programmes=len(lignes),sources=etat,sans_programme=[z['nom'] for z in ch if not z['fin']],detail={f'{a}/{b}':n for (a,b),n in c.items()}),ensure_ascii=False))
if __name__=='__main__': main()
