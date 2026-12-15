import annoyed from '../assets/annoyed.png'
import flusteredPraise from '../assets/flustered_praise.png'
import neutral from '../assets/neutral.png'
import strict from '../assets/strict.png'
import worried from '../assets/worried.png'

const MOOD_IMAGES = {
  annoyed,
  flustered_praise: flusteredPraise,
  neutral,
  strict,
  worried,
}

export default function MoodAvatar({ mood = 'neutral', className = '' }) {
  const safeMood = MOOD_IMAGES[mood] ? mood : 'neutral'
  const label = safeMood.replace('_', ' ')

  return (
    <img
      className={`mood-avatar ${className}`.trim()}
      src={MOOD_IMAGES[safeMood]}
      alt={`AURA looks ${label}`}
    />
  )
}
