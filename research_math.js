// Pure calculations shared by the browser and offline numerical tests.
const ResearchMath = (() => {
  function decimal(a) {
    if (!Number.isFinite(a) || Math.abs(a)<100) throw Error('Use American odds of −100 or lower, or +100 or higher.');
    return 1+(a>0 ? a/100 : 100/-a);
  }
  function ev(stake, price, p) {
    const d=decimal(price);
    return {net:stake*(p*d-1), threshold:1/d, win:stake*(d-1)};
  }
  function risk(bank, stake, count) {
    const loss=Math.round(stake*100)*count/100;
    return {loss, share:loss/bank, balance:(Math.round(bank*100)-Math.round(loss*100))/100};
  }
  function fees(units, unit, fee) {
    const gross=Math.round(units*100)*Math.round(unit*100);
    return {gross:gross/10000, net:(gross-Math.round(fee*100)*100)/10000, required:fee/unit};
  }
  function prices(a,b,stake) {
    const x=decimal(a), y=decimal(b);
    return {x,y, difference:stake*Math.abs(x-y)};
  }
  function stats(w,l,p) {
    const n=w+l;
    if (!n || n>10000) throw Error('Enter 1 to 10,000 decisions in total.');
    // Relative binomial masses centered on the mode avoid factorial overflow.
    const m=Math.floor((n+1)*p);
    let sum=1, tail=Number(m>=w), t=1;
    for (let k=m;k>0;k--) {
      t*=k/(n-k+1)*((1-p)/p);
      sum+=t;
      if (k-1>=w) tail+=t;
    }
    t=1;
    for (let k=m;k<n;k++) {
      t*=(n-k)/(k+1)*(p/(1-p));
      sum+=t;
      if (k+1>=w) tail+=t;
    }
    const r=w/n, z=1.959963984540054, den=1+z*z/n;
    const center=(r+z*z/(2*n))/den;
    const half=z*Math.sqrt(r*(1-r)/n+z*z/(4*n*n))/den;
    return {tail:tail/sum, rate:r, low:w?center-half:0, high:l?center+half:1};
  }
  function path(bank, changes) {
    const cents=x=>Math.round(x*100);
    let b=cents(bank), peak=b, worst=0, dip=0, streak=0, longest=0;
    const points=[bank];
    for (const change of changes) {
      b+=cents(change);
      if (b<0) throw Error('These results exceed the starting funds. Check the balance and order.');
      peak=Math.max(b,peak);
      worst=Math.max(worst,peak-b);
      dip=Math.max(dip,(peak-b)/peak);
      streak=change<0 ? streak+1 : change===0 ? streak : 0;
      longest=Math.max(longest,streak);
      points.push(b/100);
    }
    return {points,worst:worst/100,dip,longest,balance:b/100};
  }
  return {decimal,ev,risk,fees,prices,stats,path};
})();
if (typeof module!=='undefined') module.exports=ResearchMath;
