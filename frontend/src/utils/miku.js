// Expression names match files in public/miku/<name>.png
export const EXPRESSIONS = ['neutral', 'happy', 'flustered', 'worried', 'annoyed', 'thinking', 'surprised', 'sad']

// Home-tab mood (from the backend) -> resting expression
const MOOD_TO_EXPRESSION = {
  flustered_praise: 'flustered',
  neutral: 'neutral',
  worried: 'worried',
  annoyed: 'annoyed',
  strict: 'annoyed',
}
export const expressionForMood = (mood) => MOOD_TO_EXPRESSION[mood] || 'neutral'

// Reads Miku's reply and picks the expression that fits it best.
const RULES = [
  ['flustered', /\b(b-?baka|not that i|blush|embarrass|flustered|don'?t get the wrong idea|it'?s not like)\b/i],
  ['annoyed', /\b(hmph|tsk|annoy|ridiculous|idiot|stupid|nonsense|lazy|unacceptable|seriously)\b/i],
  ['worried', /\b(worr|exhaust|burnout|overwork|dangerous|careful|too little|not enough|risk is high|high risk|rest)\b/i],
  ['sad', /\b(sorry|sad|offline|cannot think|can't think|unavailable|failed)\b/i],
  ['surprised', /\b(wow|whoa|really\?|huh|no way|surpris)\b/i],
  ['happy', /\b(proud|great|good job|well done|nice|thank|glad|happy|excellent|keep it up|healthy)\b/i],
]

export function pickExpression(text, fallback = 'neutral') {
  if (!text) return fallback
  for (const [name, re] of RULES) if (re.test(text)) return name
  return fallback
}
