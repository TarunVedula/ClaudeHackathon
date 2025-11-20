import { createClient } from '@supabase/supabase-js'
import { NextResponse } from 'next/server'
import Anthropic from '@anthropic-ai/sdk'

// Try both with and without NEXT_PUBLIC_ prefix for compatibility
const supabase = createClient(
  process.env.SUPABASE_URL || process.env.NEXT_PUBLIC_SUPABASE_URL || '', 
  process.env.SUPABASE_ANON_KEY || process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || ''
)

const anthropic = new Anthropic({
  apiKey: process.env.ANTHROPIC_API_KEY || '',
})

// Use Anthropic Claude to match query with camera descriptions
// Returns array of camera matches with similarity scores
async function matchCamerasWithClaude(
  query: string, 
  cameras: Array<{ camera_id: string; latitude: number; longitude: number; description: string }>
): Promise<Array<{ camera_id: string; latitude: number; longitude: number; similarity: number }>> {
  try {
    // Limit to top 50 cameras to avoid token limits
    const camerasToMatch = cameras.slice(0, 50)
    
    // Build prompt with all camera descriptions
    const cameraDescriptions = camerasToMatch.map((cam, idx) => 
      `${idx + 1}. Camera ID: ${cam.camera_id}\n   Description: ${cam.description}`
    ).join('\n\n')

    const prompt = `You are matching a search query with CCTV camera descriptions. 

Search Query: "${query}"

Here are the camera descriptions:
${cameraDescriptions}

Please return a JSON array of the top 25 most relevant cameras, ranked by similarity to the query. Each item should have:
- camera_id: the camera ID
- similarity: a score from 0.0 to 1.0 indicating how well it matches the query

Return ONLY valid JSON, no other text. Format:
[
  {"camera_id": "uuid", "similarity": 0.95},
  {"camera_id": "uuid", "similarity": 0.87},
  ...
]`

    // Use Claude 3 Haiku if Sonnet is not available (works with basic API access)
    const message = await anthropic.messages.create({
      model: 'claude-3-haiku-20240307',
      max_tokens: 4096,
      messages: [
        {
          role: 'user',
          content: prompt,
        },
      ],
    })

    const responseText = message.content[0].type === 'text' 
      ? message.content[0].text 
      : '[]'

    // Extract JSON from response (Claude sometimes wraps it in markdown)
    const jsonMatch = responseText.match(/\[[\s\S]*\]/)
    const jsonText = jsonMatch ? jsonMatch[0] : responseText
    const matches = JSON.parse(jsonText)

    // Map back to full camera data with locations
    const cameraMap = new Map(camerasToMatch.map(cam => [cam.camera_id, cam]))
    
    return matches
      .filter((match: any) => cameraMap.has(match.camera_id))
      .map((match: any) => {
        const cam = cameraMap.get(match.camera_id)!
        return {
          camera_id: cam.camera_id,
          latitude: cam.latitude,
          longitude: cam.longitude,
          similarity: match.similarity || 0
        }
      })
  } catch (error: any) {
    console.error('Claude matching error:', error)
    // Fallback: return cameras with random similarity scores
    return cameras.slice(0, 25).map(cam => ({
      camera_id: cam.camera_id,
      latitude: cam.latitude,
      longitude: cam.longitude,
      similarity: Math.random()
    }))
  }
}

export async function GET(request: Request) {
  const { searchParams } = new URL(request.url)
  const query = searchParams.get('q')

  if (!query) {
    return NextResponse.json({ error: 'Query parameter is required' }, { status: 400 })
  }

  try {
    console.log('Fetching cameras from Supabase...')
    // Fetch cameras with descriptions from Supabase
    const { data: allCameras, error: fetchError } = await supabase
      .from('cameras')
      .select('camera_id, latitude, longitude, description')
      .limit(50) // Limit to 50 for Claude matching

    if (fetchError) {
      console.error('Error fetching cameras:', fetchError)
      throw new Error(`Error fetching cameras: ${fetchError.message}`)
    }

    if (!allCameras || allCameras.length === 0) {
      return NextResponse.json({ error: 'No cameras found in the database' }, { status: 404 })
    }

    // Filter out cameras without descriptions
    const camerasWithDescriptions = allCameras.filter(
      (cam: any) => cam.description && cam.description.trim().length > 0
    )

    if (camerasWithDescriptions.length === 0) {
      // If no descriptions yet, return random cameras
      console.log('No cameras with descriptions found. Returning random cameras.')
      const randomCameras = allCameras.slice(0, 25).map((cam: any) => ({
        camera_id: cam.camera_id,
        latitude: cam.latitude,
        longitude: cam.longitude,
        similarity: Math.random()
      }))

      return NextResponse.json({ 
        bestMatch: randomCameras[0].camera_id
      })
    }

    console.log(`Matching query with ${camerasWithDescriptions.length} cameras using Claude...`)
    // Use Claude to match query with camera descriptions
    const matchedCameras = await matchCamerasWithClaude(query, camerasWithDescriptions)

    console.log(`Found ${matchedCameras.length} matches`)
    console.log('Matched cameras:', JSON.stringify(matchedCameras, null, 2))

    const bestMatch = matchedCameras[0]?.camera_id || allCameras[0].camera_id

    return NextResponse.json({ bestMatch })
  } catch (error: any) {
    console.error('Search error:', error)
    console.error('Error stack:', error.stack)
    return NextResponse.json({ 
      error: error.message || 'An unknown error occurred',
      stack: process.env.NODE_ENV === 'development' ? error.stack : undefined
    }, { status: 500 })
  }
}

