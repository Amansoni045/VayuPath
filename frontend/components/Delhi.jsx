function Trees({ x, y, size = 1, shade = "#459487" }) {
  return <g transform={`translate(${x} ${y}) scale(${size})`} fill={shade}>
    <path d="M-44 0Q-50-20-31-22Q-30-45-9-40Q8-60 22-36Q41-39 37-21Q52-18 48 0Z"/>
    <path d="M-33-22Q-24-44-7-34Q1-49 17-38Q1-41-5-29Q-22-38-33-22" fill="#fff" opacity=".16"/>
  </g>
}

function Gate() {
  return <g transform="translate(408 42)">
    <path fill="#af6445" d="M-2 130V28L18 17H92L110 29V131H76V90C76 48 37 48 37 91V131Z"/>
    <path fill="#ffca85" d="M0 130V26H91V130H68V86C68 49 24 49 24 86V130Z"/>
    <path fill="#e19a61" d="M0 88H24V130H0ZM68 88H91V130H68Z"/>
    <path fill="#bb6b49" d="M91 26L110 29V130H91Z"/>
    <path fill="#df935a" d="M-2 26V16H8V7H83V16H94V26ZM20 7V2H71V7Z"/>
    <path fill="#9b593d" d="M83 7L99 13V16L112 20V31L94 26V16H83Z"/>
    <path fill="#ffdd9f" d="M6 6H84V10H6ZM-4 15H95V19H-4ZM-5 26H96V30H-5ZM-3 47H94V51H-3Z"/>
    <path fill="#cf804f" d="M-2 30H91V33H-2ZM-2 51H91V55H-2Z"/>
    <path d="M0 87H23C23 43 69 43 69 87H91" fill="none" stroke="#c3794d" strokeWidth="3"/>
    {[0,69].map(x => <g key={x} transform={`translate(${x} 0)`}>
      <path fill="#e69a60" d="M4 56H18V84H4Z"/>
      <path fill="#f7bb79" d="M3 92H19V119H3ZM-3 84H25V89H-3ZM-3 119H25V124H-3Z"/>
      <path fill="#bc6947" d="M-4 124H26V132H-4Z"/>
      <circle cx="11" cy="40" r="4" fill="#d98b56" stroke="#ffe0ac" strokeWidth="1.4"/>
    </g>)}
    <text x="46" y="43" fontFamily="serif" fontSize="7" letterSpacing="2" textAnchor="middle" fill="#9e5538">INDIA</text>
  </g>
}

function Metro() {
  return <g transform="translate(572 97) rotate(-4)">
    {[18,102,186,270,354].map(x => <path key={x} transform={`translate(${x} 0)`}
      d="M0 23H32L22 35V110H11V35Z" fill="#599994"/>)}
    <path d="M-15 20H444V28H-15Z" fill="#367777"/>
    <path d="M-15 20H444" stroke="#f5f4cf" strokeWidth="3"/>
    {[0,79,158,237,316].map(x => <g key={x} transform={`translate(${x} 0)`}>
      <path fill="#faf7df" d="M0 18V11Q4-3 17-3H77V18Z"/>
      <path fill="#255567" d="M1 11Q4 1 13 0L10 11Z"/>
      {[16,26,39,49,62].map(a=><rect key={a} x={a} width="8" height="9" rx="1.3" fill="#41687a"/>)}
      <path d="M0 13H77" stroke="#f67548" strokeWidth="3"/>
      <path d="M35 0V17M59 0V17M76-2V18" stroke="#38717f" opacity=".55"/>
    </g>)}
  </g>
}

export default function Delhi() {
  return <svg className="delhi" viewBox="0 0 900 215" fill="none" aria-hidden="true">
    <defs>
      <linearGradient id="sun" x2="0" y2="1">
        <stop stopColor="#ffbb57"/><stop offset="1" stopColor="#ffeeb9"/>
      </linearGradient>
      <linearGradient id="fade">
        <stop stopColor="white" stopOpacity="0"/><stop offset=".26" stopColor="white"/>
      </linearGradient>
      <mask id="haze"><rect width="900" height="215" fill="url(#fade)"/></mask>
    </defs>
    <g mask="url(#haze)">
      <circle cx="381" cy="104" r="76" fill="#fff7cf" opacity=".46"/>
      <circle cx="381" cy="104" r="63" fill="url(#sun)"/>
      <g fill="white" opacity=".82">
        <path d="M127 73Q146 59 170 64Q181 39 214 51Q228 48 239 62Q264 62 279 73Z"/>
        <path d="M519 60Q530 51 544 53Q560 26 584 44Q612 37 640 60Z"/>
        <path d="M316 92H210Q250 79 263 85Q288 78 316 92M795 30H686Q713 20 731 22Q748 5 772 23Z"/>
      </g>
      <g fill="#92c6c2" opacity=".64">
        {Array.from({length:48}, (_,i) => <rect key={i} x={i*20} y={103+(i*37)%46} width={12+i%17} height="90"/>)}
        <path d="M539 144V88H545V78H555V88H562V144M666 122V61H675V54H688V65H694V122M702 120V41H726V120"/>
      </g>
      <g fill="#68a9a5">
        <path d="M196 156V119H209V112H246V119H258V156ZM211 110Q201 95 225 81Q249 95 241 110Z"/>
        <path d="M225 73V93M209 109H244M198 114V91M254 114V91" stroke="#68a9a5" strokeWidth="2"/>
        <path d="M172 150V105H177V150M274 150V105H279V150M166 104H182L175 94ZM269 104H284L276 94Z"/>
        <path d="M570 140L579 43L585 43L594 140ZM582 27L585 43H579Z"/>
        {[49,67,87,111].map((y,i)=><rect key={y} x={576-i*2} y={y} width={12+i*4} height="3"/>)}
      </g>
      <g stroke="#326368" strokeWidth="2" strokeLinecap="round">
        <path d="M291 40q7 0 10 6q1-7 10-10M325 27q5-1 8 3q1-5 7-6M306 61q5-1 7 3q3-5 8-6M638 33q5-1 9 5q1-6 8-8"/>
      </g>
      {Array.from({length:16},(_,i)=><Trees key={i} x={60*i} y={176} size={.78+i%4*.12} shade="#65ad98"/>)}
      <Metro/>
      <Gate/>
      <path d="M0 167Q130 183 265 164Q355 152 465 175Q703 174 900 134V215H0Z" fill="#58a998"/>
      {[40,124,200,256,315,363,554,620,692,746,838,890].map((x,i)=>
        <Trees key={x} x={x} y={184} size={.64+i%3*.27} shade={i%2 ? "#369282" : "#338278"}/>)}
      <path d="M0 181Q240 156 380 187Q613 192 900 149V215H0Z" fill="#24796f"/>
      <Trees x={780} y={158} size={1.7} shade="#24796f"/>
      <Trees x={863} y={156} size={2.7} shade="#14605e"/>
      <Trees x={687} y={200} size={1.4} shade="#17685e"/>
      <Trees x={219} y={196} size={1.2} shade="#216c66"/>
    </g>
  </svg>
}
