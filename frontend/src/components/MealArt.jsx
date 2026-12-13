import { useState } from 'react'

// Decorative category drawings. Only a meal-specific API photo may replace them.
const bread = '#f3a540',
  toast = '#ffdb86',
  green = '#78be62',
  red = '#ef6444',
  cheese = '#ffc022',
  cream = '#fff6d8'
function Bagel() {
  return (
    <>
      <path fill={bread} d="M24 62Q18 98 80 98T136 62Z" />
      <path fill={cream} d="M24 53Q8 72 42 75Q52 86 68 80Q89 91 101 80Q138 81 137 59Z" />
      <path
        fill={green}
        d="M26 48Q5 60 30 65Q38 78 57 67Q70 82 85 68Q103 80 113 66Q145 68 132 48Z"
      />
      <path
        fill={bread}
        fillRule="evenodd"
        d="M23 50C22 3 136 2 137 50C139 79 20 79 23 50ZM65 37C66 27 94 27 95 37Q80 45 65 37Z"
      />
      <path
        stroke={cream}
        d="M41 38l4 -4m6 17 5 2m-23-3 4 3m23-27 4-2m12 29 4-1m17 2 5-3m8-17 4 4m-18-13 4 2m18 22 5 1"
      />
    </>
  )
}
function Taco() {
  return (
    <>
      <path fill={bread} d="M14 70Q22 3 79 20Q120 19 145 83L130 95 24 88Z" />
      <path
        fill={green}
        d="M11 78Q2 66 15 58Q5 45 26 43Q19 25 40 32Q48 9 62 26Q80 6 91 30Q115 18 114 42L116 80Z"
      />
      <path fill={red} d="M18 67Q22 40 42 50Q48 26 66 40Q79 23 98 41L72 81Z" />
      <path
        fill={toast}
        d="M14 69Q23 99 33 71Q57 5 110 36Q135 51 145 89Q144 95 132 95L32 93Q14 93 14 69Z"
      />
      <path stroke="#d27a25" d="M56 71h1m11-16h1m20 22h1m-3-14h1m23-5h1m7 21h1M92 48h1M48 82h1" />
    </>
  )
}
function Sandwich({ long }) {
  return (
    <>
      <path fill={bread} d="M16 71Q19 95 35 95H128Q143 93 144 71Z" />
      <path
        fill={green}
        d="M18 54Q-1 66 20 72Q25 88 44 75Q58 90 74 74Q89 88 106 76Q122 90 137 74Q157 71 144 53Z"
      />
      <path fill={red} d="M20 45H142V62Q116 72 77 60Q41 73 20 61Z" />
      <path fill={cheese} d="M20 44L54 72L78 50L110 66L142 41Z" />
      {long ? (
        <>
          <path
            fill={bread}
            d="M11 49Q13 16 56 17H114Q147 18 149 44Q150 53 136 53H22Q9 54 11 49Z"
          />
          <path stroke={toast} strokeWidth="7" d="M56 22l-13 15m44-15L74 37m43-15-12 14" />
        </>
      ) : (
        <>
          <path fill={bread} d="M18 38L80 11L145 40V55H16Z" />
          <path fill={cream} d="M16 41Q11 34 23 31L76 10Q81 8 90 12L144 35Q152 42 137 42Z" />
          <path stroke={bread} d="M57 30l23-9m5 2 18 7" />
        </>
      )}
    </>
  )
}
function Bowl() {
  return (
    <>
      <path fill={green} d="M25 56Q6 26 39 33Q34 12 54 22Q72 1 80 33Q98 14 113 29Q151 24 133 56Z" />
      <path fill={cheese} d="M33 53Q38 24 66 35Q83 19 105 51Z" />
      <path fill={cream} d="M85 54C73 13 116 1 123 33Q129 49 114 57Z" />
      <circle fill={bread} cx="104" cy="37" r="10" />
      <path fill={cream} d="M58 81V98H102V81Z" />
      <path fill="#7fb3e9" d="M18 49H142Q136 93 80 93T18 49Z" />
      <path fill={cream} d="M19 49H141Q148 49 143 58H17Q12 49 19 49Z" />
      <path stroke={cream} d="M42 69Q47 77 59 79" />
    </>
  )
}
export function MealArt({ meal }) {
  const [failed, setFailed] = useState(false)
  if (meal.image_url?.startsWith('https://') && !failed)
    return (
      <img
        loading="lazy"
        src={meal.image_url}
        referrerPolicy="no-referrer"
        alt=""
        onError={() => setFailed(true)}
      />
    )
  const name = meal.name
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 160 112"
      stroke="#192d49"
      strokeWidth="3.4"
      strokeLinejoin="round"
      strokeLinecap="round"
    >
      <ellipse fill="#132642" opacity=".12" stroke="none" cx="80" cy="99" rx="61" ry="6" />
      <g transform="rotate(-6 80 56)">
        {/bagel/i.test(name) ? (
          <Bagel />
        ) : /taco|quesadilla/i.test(name) ? (
          <Taco />
        ) : /sandwich|bread|melt|sando/i.test(name) ? (
          <Sandwich />
        ) : /banh mi|burrito|burger/i.test(name) ? (
          <Sandwich long />
        ) : (
          <Bowl />
        )}
      </g>
    </svg>
  )
}
