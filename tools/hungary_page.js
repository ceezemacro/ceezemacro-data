// Hungary page: which data file, how each chart is drawn, and the data-driven headlines.
const HOLDERS = [['nonres','Non-residents','s1'],['ci','Credit institutions and money market funds','s2'],['hh','Households and firms','s3'],['ofc','Other financial corporations','s4'],['cb','Central bank','s5']];
const CPI_GROUPS = [['c_food','Food','s1'],['c_ind','Industrial goods','s2'],['c_mserv','Market services','s3'],['c_menergy','Market energy','s4'],['c_alc','Alcohol and tobacco','s5'],['c_fuel','Fuel','s6'],['c_reg','Regulated prices','s7']];
window.PAGE = {
  data: 'data_hu.json',
  charts: {
    cpi:    {src:'cpi', type:'bars', dp:1, unit:'%', series:CPI_GROUPS, overlay:['headline','Headline inflation']},
    cpil:   {src:'cpi', type:'line', dp:1, unit:'%', zero:true, series:[['headline','Headline','brand'],['mserv','Market services','s3'],['food','Food','s1'],['ind','Industrial goods','s2'],['reg','Regulated prices','s7']]},
    gdp:    {src:'gdp', type:'bars', q:true, dp:1, unit:'%', series:[['yoy','Real GDP, y/y','brand']]},
    unemp:  {src:'unemp', type:'line', dp:1, unit:'%', zero:true, series:[['rate','Unemployment rate','brand']]},
    house:  {src:'house', type:'line', q:true, dp:1, series:[['agg','Hungary','brand'],['bud','Budapest','s1'],['cities','Other towns and cities','s2'],['villages','Villages','s4']]},
    ca:     {src:'ca', type:'bars', q:true, dp:2, unit:' bn', unitLabel:'EUR bn', series:[['q','Quarterly balance','s1']], overlay:['roll','Rolling four-quarter sum']},
    fx:     {src:'fx', type:'line', dp:1, series:[['avg','EURHUF, monthly average','brand']]},
    reer:   {src:'reer', type:'line', dp:1, series:[['neer','Nominal (NEER)','s1'],['reer_cpi','Real, CPI-based','s2'],['reer_ppi','Real, PPI-based','s3']]},
    res:    {src:'res', type:'area', dp:1, unit:' bn', unitLabel:'EUR bn', series:[['fx','Foreign currency','s1'],['gold','Gold','s2'],['sdr','SDRs','s3'],['imf','IMF reserve position','s4'],['other','Other reserve assets','s5']]},
    gshare: {src:'res', type:'line', dp:1, unit:'%', zero:true, series:[['goldshare','Gold share of reserves','brand']]},
    cgd:    {src:'cgd', type:'area', dp:1, unit:' tn', unitLabel:'HUF tn', series:HOLDERS},
    flow:   {src:'flow', type:'bars', dp:2, unit:' tn', unitLabel:'HUF tn', series:HOLDERS, overlay:['total','All holders']},
    shares: {src:'cgd', type:'line', dp:1, unit:'%', zero:true, series:[['nonres_share','Non-residents','s1'],['hh_share','Households','s3']]},
    ggd:    {src:'ggd', type:'line', q:true, dp:1, unit:'%', zero:true, series:[['foreign','Held abroad','s1'],['fxshare','In foreign currency','s2']]},
  },
  setup(D, {num, signed, last, fmtDate, setText, tilesHTML}) {
    const c = D.cpi, ca = D.ca, rs = D.res, cg = D.cgd, gg = D.ggd, fx = D.fx, re = D.reer, ho = D.house;
    tilesHTML([
      ['Inflation, year on year', num(last(c.headline),1), '%', `from ${num(last(c.headline,12),1)}% a year earlier; services ${num(last(c.mserv),1)}%`],
      ['Current account, 4-quarter sum', signed(last(ca.roll),1), 'EUR bn', `from ${signed(last(ca.roll,4),1)}bn a year earlier`],
      ['Government securities held abroad', num(last(cg.nonres_share),1), '%', `${signed(last(cg.nonres_share)-last(cg.nonres_share,12),1)}pp in a year; households ${num(last(cg.hh_share),1)}%`],
      ['International reserves', num(last(rs.total),1), 'EUR bn', `${num(last(rs.goldshare),1)}% held in gold`],
    ]);
    setText('asof', `Latest: CPI ${fmtDate(last(c.dates))}, current account ${fmtDate(last(ca.dates), true)}, reserves ${fmtDate(last(rs.dates))}, debt holders ${fmtDate(last(cg.dates))}.`);
    setText('t-hero', `Hungarian inflation is ${num(last(c.headline),1)}%, with services prices up ${num(last(c.mserv),1)}%`);

    // the group adding most to inflation, and the one pulling it down most
    const names = {c_food:'food', c_ind:'industrial goods', c_mserv:'market services', c_menergy:'market energy', c_alc:'alcohol and tobacco', c_fuel:'fuel', c_reg:'regulated prices'};
    const cs = Object.keys(names).map(k => [k, last(c[k])]).sort((a, b) => b[1] - a[1]);
    const top = names[cs[0][0]], low = cs[cs.length - 1];
    const cap = s => s[0].toUpperCase() + s.slice(1);
    setText('t-cpi', `${cap(top)} ${top.endsWith('s') ? 'add' : 'adds'} the most to inflation` + (low[1] < 0 ? `, while ${names[low[0]]} ${names[low[0]].endsWith('s') ? 'pull' : 'pulls'} it down` : ''));
    setText('t-cpil', `Market services inflation is ${num(last(c.mserv),1)}%, against ${num(last(c.headline),1)}% overall`);
    const g = last(D.gdp.yoy);
    setText('t-gdp', `GDP ${g >= 0 ? 'grew' : 'shrank'} ${num(Math.abs(g),1)}% on a year earlier in ${fmtDate(last(D.gdp.dates), true)}`);
    const u = last(D.unemp.rate), u12 = last(D.unemp.rate, 12);
    setText('t-unemp', `Unemployment is ${num(u,1)}%, ${Math.abs(u - u12) < 0.05 ? 'unchanged' : (u > u12 ? 'up' : 'down') + ' from ' + num(u12,1) + '%'} a year earlier`);
    const hy = (last(ho.agg) / last(ho.agg, 4) - 1) * 100;
    setText('t-house', `Real house prices are ${hy >= 0 ? 'up' : 'down'} ${num(Math.abs(hy),1)}% on a year earlier`);

    const r = last(ca.roll);
    setText('t-ca', `The current account shows a EUR ${num(Math.abs(r),1)}bn ${r >= 0 ? 'surplus' : 'deficit'} over the past four quarters`);
    const fch = (last(fx.avg, 12) / last(fx.avg) - 1) * 100;      // change in the forint's value
    setText('t-fx', `In ${fmtDate(last(fx.dates))}, the forint was ${num(Math.abs(fch),1)}% ${fch >= 0 ? 'stronger' : 'weaker'} against the euro than a year earlier`);
    const up = D.neer_up_is_weaker, n0 = last(re.neer), r0 = last(re.reer_cpi);
    const nomWeaker = up ? n0 > 100 : n0 < 100, realWeaker = up ? r0 > 100 : r0 < 100;
    setText('t-reer', nomWeaker && !realWeaker ? 'The forint is weaker than in 2000 in nominal terms but stronger in real terms'
      : !nomWeaker && realWeaker ? 'The forint is stronger than in 2000 in nominal terms but weaker in real terms'
      : `The forint is ${nomWeaker ? 'weaker' : 'stronger'} than in 2000 in both nominal and real terms`);
    setText('n-reer', up ? 'A higher index means a weaker forint.' : 'A higher index means a stronger forint.');

    setText('t-res', `Reserves total EUR ${num(last(rs.total),1)}bn, ${num(last(rs.fx) / last(rs.total) * 100, 0)}% of it in foreign currency`);
    setText('t-gshare', `Gold is ${num(last(rs.goldshare),1)}% of reserves, up from ${num(rs.goldshare[0],1)}% in ${rs.dates[0].slice(0,4)}`);
    setText('t-cgd', `Central government securities total HUF ${num(last(cg.total),1)}tn at market value`);
    // who bought the most, and who sold, over the past 12 months
    const hn = {nonres:'Non-residents', ci:'Banks and money market funds', hh:'Households and firms', ofc:'Other financial firms', cb:'The central bank'};
    const fl = Object.keys(hn).map(k => [k, last(D.flow[k])]).sort((a, b) => b[1] - a[1]);
    const sold = fl.filter(([, v]) => v < 0);
    setText('t-flow', `${hn[fl[0][0]]} bought a net HUF ${num(fl[0][1],1)}tn over the past year, the most of any group` +
      (sold.length ? `; ${sold.map(([k]) => hn[k].replace(/^The /, 'the ')).join(' and ')} ${sold.length > 1 || hn[sold[0][0]].endsWith('s') ? 'were net sellers' : 'was a net seller'}` : ''));
    setText('t-shares', `Non-residents hold ${num(last(cg.nonres_share),1)}% of central government securities; households ${num(last(cg.hh_share),1)}%`);
    setText('t-ggd', `${num(last(gg.fxshare),0)}% of government debt is in foreign currency, and ${num(last(gg.foreign),0)}% is held abroad`);
  },
};
