/** Decorative village illustration, not a detected or actionable base map. */
export default function WarMap() {
  const towers = [[240,210],[470,210],[240,365],[470,365],[355,170],[355,410]];
  return <svg className="war-map" viewBox="0 0 720 520" role="img" aria-label="Illustrated fantasy village with stone walls, towers and a central Town Hall. Decorative preview.">
    <defs>
      <pattern id="grass" width="38" height="38" patternUnits="userSpaceOnUse" patternTransform="rotate(30)"><rect width="38" height="38" fill="#426b38"/><path d="M0 0H38V38" fill="none" stroke="#739450" strokeOpacity=".15"/></pattern>
      <linearGradient id="roof" x2="0" y2="1"><stop stopColor="#8cc8ce"/><stop offset="1" stopColor="#267080"/></linearGradient>
      <filter id="shadow"><feDropShadow dx="0" dy="12" stdDeviation="8" floodOpacity=".35"/></filter>
      <g id="tree"><ellipse cy="17" rx="17" ry="8" fill="#152d22" opacity=".35"/><path d="M-3 17V-14H4V17" fill="#694c30"/><path d="M0-49L-20-12H-12L-26 5H26L12-12H20Z" fill="#244b35"/><path d="M0-49V5H26L12-12H20Z" fill="#183e30"/><path d="M0-49L-20-12H-12" fill="none" stroke="#527548" strokeWidth="3"/></g>
      <g id="tower"><ellipse cy="25" rx="31" ry="14" fill="#213a29" opacity=".5"/><path d="M-21-4L0-15L23-3V23L0 34L-21 22Z" fill="#777e76"/><path d="M0 9L23-3V23L0 34Z" fill="#4b5352"/><path d="M-26-9L0-23L28-9L0 6Z" fill="#bcc0a8"/><path d="M-26-9V0L0 14L28 0V-9L0 6Z" fill="#737e77"/><ellipse cy="-15" rx="15" ry="10" fill="#424b51"/><path d="M-5-18L13-39L24-34L7-10Z" fill="#313c41"/><ellipse cx="19" cy="-37" rx="7" ry="5" fill="#111e22"/></g>
    </defs>
    <ellipse cx="360" cy="296" rx="306" ry="201" fill="#15291e" opacity=".5"/>
    <path d="M65 205L355 52L662 222V346L371 503L65 332Z" fill="#3b4931"/>
    <path d="M65 205L355 52L662 222L371 392Z" fill="url(#grass)"/>
    <path d="M65 205V332L371 503V392Z" fill="#35532f"/>
    <path d="M371 392L662 222V346L371 503Z" fill="#2c442c"/>
    <path d="M84 330L370 485L643 340" fill="none" stroke="#6c7443" strokeWidth="5"/>
    <g opacity=".55" fill="#6e8d4a">{Array.from({length:24},(_,i)=><circle key={i} cx={120+(i*79)%485} cy={160+(i*43)%180} r={2+(i%4)}/>)}</g>
    <g transform="translate(0 -36)" filter="url(#shadow)">
      <path d="M206 237L350 158L514 248L370 334Z" fill="#728049" stroke="#343f32" strokeWidth="20"/>
      <path d="M206 222L350 143L514 233L370 319Z" fill="none" stroke="#adb09a" strokeWidth="14" strokeDasharray="15 3"/>
      <path d="M258 250L354 197L454 253L360 308Z" fill="#8d9260"/>
      <path d="M310 226L357 199L408 227V278L358 306L310 279Z" fill="#a9a48a"/>
      <path d="M358 252L408 227V278L358 306Z" fill="#646f67"/>
      <path d="M298 223L357 170L420 224L358 258Z" fill="url(#roof)" stroke="#b1c5ad" strokeWidth="3"/>
      <path d="M357 170V258L420 224Z" fill="#357c88"/>
      <path d="M342 280V260Q354 246 365 260V292" fill="#273a3a" stroke="#c9b773" strokeWidth="4"/>
      <path d="M356 171V127" stroke="#d9c38b" strokeWidth="4"/><path d="M359 127L391 135L359 145Z" fill="#d8aa4e"/>
      {towers.map(([x,y],i)=><use key={i} href="#tower" transform={`translate(${x} ${y-25}) scale(.8)`}/>)}
      {[[175,260],[535,290],[310,360],[425,150]].map(([x,y],i)=><g key={i} transform={`translate(${x} ${y})`}><path d="M-23 0L0-13L24 0V23L0 37L-23 24Z" fill="#a38259"/><path d="M-29 0L0-30L30 0L0 16Z" fill={i%2 ? '#865487':'#aa6543'}/><path d="M-6 29V14H5V34" fill="#493d32"/></g>)}
    </g>
    {[[91,207],[133,177],[172,136],[219,112],[563,192],[606,223],[624,277],[127,307],[171,342],[216,367],[511,365],[557,338]].map(([x,y],i)=><use key={i} href="#tree" transform={`translate(${x} ${y}) scale(${.75+i%3*.15})`}/>)}
    <path d="M498 401L543 375" stroke="#eed28a" strokeWidth="2" opacity=".7"/>
    <circle cx="498" cy="401" r="5" fill="#eed28a"/><text x="550" y="378" fill="#eedcb0" fontSize="12" fontFamily="sans-serif" letterSpacing="2">WAR PREP</text>
  </svg>;
}
