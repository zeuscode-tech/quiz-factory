import { useEffect, useMemo, useState } from 'react'

type Media = { url: string; source_url: string; author: string; license: string; license_url: string }
type Topic = {
  slug: string; title: string; rank: number; views: number; article_url: string; summary: string;
  snapshot_date: string; snapshot_url: string; metric_label: string; image: Media
}
type Question = {
  id: number; position: number; prompt: string; mechanism: 'text' | 'image'; options: string[];
  fact_source_url: string; media: Media | null
}
type Quiz = { id: number; position: number; title: string; subtitle: string; questions: Question[] }
type Result = { correct: number; total: number; percent: number; review: { question_id: number; correct_answer: string; is_correct: boolean }[] }
type TopicsResponse = { mode: string; source: { name: string; period_label: string; metric_label: string; snapshot_url: string }; topics: Topic[] }

const formatNumber = new Intl.NumberFormat('ru-RU')

export default function App() {
  const [data, setData] = useState<TopicsResponse | null>(null)
  const [selectedSlug, setSelectedSlug] = useState<string>('')
  const [quizzes, setQuizzes] = useState<Quiz[]>([])
  const [activeQuiz, setActiveQuiz] = useState<Quiz | null>(null)
  const [answers, setAnswers] = useState<Record<number, string>>({})
  const [result, setResult] = useState<Result | null>(null)
  const [loading, setLoading] = useState(true)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState('')

  const selectedTopic = useMemo(
    () => data?.topics.find((topic) => topic.slug === selectedSlug) ?? null,
    [data, selectedSlug],
  )

  const loadTopics = async () => {
    setLoading(true)
    setError('')
    try {
      const response = await fetch('/api/topics')
      if (!response.ok) throw new Error('Не удалось загрузить сохранённый снимок тем')
      const payload: TopicsResponse = await response.json()
      setData(payload)
      setSelectedSlug((current) => current || payload.topics[0]?.slug || '')
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Неизвестная ошибка')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { void loadTopics() }, [])

  const generate = async () => {
    if (!selectedSlug) return
    setGenerating(true)
    setError('')
    setQuizzes([])
    setActiveQuiz(null)
    setResult(null)
    try {
      const response = await fetch(`/api/topics/${selectedSlug}/generate`, { method: 'POST' })
      if (!response.ok) throw new Error('Генерация не завершилась. Повторите действие.')
      const payload: { quizzes: Quiz[] } = await response.json()
      setQuizzes(payload.quizzes)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Неизвестная ошибка')
    } finally {
      setGenerating(false)
    }
  }

  const startQuiz = (quiz: Quiz) => {
    setActiveQuiz(quiz)
    setAnswers({})
    setResult(null)
    requestAnimationFrame(() => document.querySelector('#play')?.scrollIntoView({ behavior: 'smooth' }))
  }

  const submit = async () => {
    if (!activeQuiz) return
    setError('')
    try {
      const response = await fetch(`/api/quizzes/${activeQuiz.id}/submit`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ answers }),
      })
      if (!response.ok) throw new Error('Не удалось посчитать результат. Попробуйте ещё раз.')
      setResult(await response.json())
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Неизвестная ошибка')
    }
  }

  return (
    <main>
      <header className="topbar">
        <a className="brand" href="#top" aria-label="Quiz Factory — наверх"><span>QF</span> Quiz Factory</a>
        <div className="demo-pill"><i /> Демо · офлайн-снимок</div>
      </header>

      <section className="hero" id="top">
        <p className="eyebrow">Фабрика проверяемых историй</p>
        <h1>Тема вошла в тренд.<br /><em>Сыграем?</em></h1>
        <p className="hero-copy">Берём реальные просмотры Wikipedia, связываем каждый вопрос с фактом и собираем пять коротких игр.</p>
        <div className="hero-stats"><b>5 × 3</b><span>пять викторин<br />по три вопроса</span></div>
      </section>

      <section className="section topics-section">
        <div className="section-heading">
          <div><span className="step">01</span><h2>Выберите тему</h2></div>
          {data && <a href={data.source.snapshot_url} target="_blank" rel="noreferrer">{data.source.name} ↗</a>}
        </div>

        {loading && <div className="loading-card">Загружаем сохранённый снимок…</div>}
        {error && <div className="error-card"><strong>Этап не завершён</strong><span>{error}</span><button onClick={() => void loadTopics()}>Повторить</button></div>}
        {!loading && data?.topics.length === 0 && <div className="empty-card">В снимке пока нет тем.</div>}

        <div className="topic-grid">
          {data?.topics.map((topic) => (
            <button
              className={`topic-card ${selectedSlug === topic.slug ? 'selected' : ''}`}
              key={topic.slug}
              onClick={() => { setSelectedSlug(topic.slug); setQuizzes([]); setActiveQuiz(null); setResult(null) }}
            >
              <span className="rank">#{topic.rank} в октябре</span>
              <img src={topic.image.url} alt="" />
              <span className="topic-body">
                <strong>{topic.title}</strong>
                <span>{formatNumber.format(topic.views)} просмотров</span>
              </span>
              <span className="check">✓</span>
            </button>
          ))}
        </div>
      </section>

      {selectedTopic && (
        <section className="section source-section">
          <div className="section-heading"><div><span className="step">02</span><h2>Проверьте основу</h2></div></div>
          <div className="source-panel">
            <div>
              <p className="eyebrow">Почему популярно</p>
              <h3>{selectedTopic.title}</h3>
              <p>{selectedTopic.summary}</p>
              <p className="metric"><b>{formatNumber.format(selectedTopic.views)}</b> просмотров за октябрь 2026 · место #{selectedTopic.rank}</p>
              <div className="source-links">
                <a href={selectedTopic.article_url} target="_blank" rel="noreferrer">Источник фактов ↗</a>
                <a href={selectedTopic.snapshot_url} target="_blank" rel="noreferrer">Источник метрики ↗</a>
              </div>
            </div>
            <aside>
              <span>Медиа</span>
              <p>{selectedTopic.image.author}</p>
              <a href={selectedTopic.image.license_url} target="_blank" rel="noreferrer">{selectedTopic.image.license} ↗</a>
            </aside>
          </div>
          <button className="primary" onClick={() => void generate()} disabled={generating}>
            {generating ? 'Собираем 15 вопросов…' : 'Создать пять викторин'}
          </button>
          <p className="method-note">Генерация по прозрачным шаблонам из структурированных фактов — без имитации LLM.</p>
        </section>
      )}

      {quizzes.length > 0 && (
        <section className="section quiz-section">
          <div className="section-heading"><div><span className="step">03</span><h2>Выберите игру</h2></div><span>{quizzes.length} готово</span></div>
          <div className="quiz-grid">
            {quizzes.map((quiz, index) => (
              <article className="quiz-card" key={quiz.id}>
                <span className="quiz-number">0{index + 1}</span>
                <h3>{quiz.title}</h3><p>{quiz.subtitle}</p>
                <div><span>3 вопроса</span><span>{quiz.questions.some((q) => q.mechanism === 'image') ? 'текст + фото' : 'выбор ответа'}</span></div>
                <button onClick={() => startQuiz(quiz)}>Играть →</button>
              </article>
            ))}
          </div>
        </section>
      )}

      {activeQuiz && (
        <section className="section play-section" id="play">
          <div className="play-header"><div><p className="eyebrow">Сейчас играем</p><h2>{activeQuiz.title}</h2></div><button onClick={() => setActiveQuiz(null)} aria-label="Закрыть">×</button></div>
          {!result ? (
            <>
              <div className="questions">
                {activeQuiz.questions.map((question, index) => (
                  <article className="question" key={question.id}>
                    <div className="question-top"><span>{index + 1} / 3</span><a href={question.fact_source_url} target="_blank" rel="noreferrer">Проверить факт ↗</a></div>
                    {question.media && <figure><img src={question.media.url} alt="Подсказка к вопросу" onError={(event) => { event.currentTarget.closest('figure')?.classList.add('media-error') }} /><figcaption>{question.media.author} · <a href={question.media.license_url} target="_blank" rel="noreferrer">{question.media.license}</a></figcaption><span>Медиа не загрузилось. <button onClick={(event) => { const figure = event.currentTarget.closest('figure'); const image = figure?.querySelector('img'); if (image) { figure?.classList.remove('media-error'); image.src = `${question.media!.url}?retry=${Date.now()}` } }}>Повторить</button></span></figure>}
                    <h3>{question.prompt}</h3>
                    <div className="options">
                      {question.options.map((option) => (
                        <button className={answers[question.id] === option ? 'chosen' : ''} key={option} onClick={() => setAnswers((current) => ({ ...current, [question.id]: option }))}>{option}</button>
                      ))}
                    </div>
                  </article>
                ))}
              </div>
              <button className="primary submit" disabled={Object.keys(answers).length !== 3} onClick={() => void submit()}>Узнать результат</button>
            </>
          ) : (
            <div className="result-card">
              <div className="score-ring"><strong>{result.correct}/{result.total}</strong><span>{result.percent}%</span></div>
              <div><p className="eyebrow">Результат сохранён</p><h3>{result.percent === 100 ? 'Безупречно!' : result.percent >= 67 ? 'Отличный заход' : 'Есть повод сыграть ещё'}</h3><p>Ответы записаны в SQLite, а правильность рассчитана на сервере.</p><button className="primary" onClick={() => { setAnswers({}); setResult(null) }}>Пройти ещё раз</button></div>
            </div>
          )}
        </section>
      )}

      <footer><span>Quiz Factory · этап 1</span><span>FastAPI · React · SQLite</span></footer>
    </main>
  )
}
