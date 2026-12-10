import { useEffect, useMemo, useState } from 'react'

type Media = { url: string; source_url: string; author: string; license: string; license_url: string }
type Topic = {
  slug: string; title: string; rank: number; views: number; article_url: string; summary: string;
  snapshot_date: string; snapshot_url: string; metric_label: string; image: Media
}
type Question = {
  id: number; position: number; prompt: string; mechanism: 'text' | 'image'; options: string[];
  fact_source_url: string; media: Media | null; correct_answer?: string
}
type Adaptation = { weight: number; previous_weight: number; event: string; effect: string }
type Quiz = { id: number; topic_slug: string; position: number; title: string; subtitle: string; status: 'draft' | 'ready'; adaptation: Adaptation; questions: Question[] }
type Result = { correct: number; total: number; percent: number; adaptation: Adaptation; review: { question_id: number; correct_answer: string; is_correct: boolean }[] }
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
  const [view, setView] = useState<'player' | 'editor'>('player')
  const [editorQuizzes, setEditorQuizzes] = useState<Quiz[]>([])
  const [editingQuizId, setEditingQuizId] = useState<number | null>(null)
  const [editingQuestionId, setEditingQuestionId] = useState<number | null>(null)
  const [draft, setDraft] = useState<{ prompt: string; options: string[]; correct_answer: string } | null>(null)
  const [adaptation, setAdaptation] = useState<Adaptation | null>(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')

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

  const loadEditor = async (slug = selectedSlug) => {
    if (!slug) return
    setBusy(true)
    setError('')
    try {
      const response = await fetch(`/api/topics/${slug}/editor`)
      if (!response.ok) throw new Error('Редактор не загрузился. Повторите действие.')
      const payload: { quizzes: Quiz[]; adaptation: Adaptation } = await response.json()
      setEditorQuizzes(payload.quizzes)
      setAdaptation(payload.adaptation)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Неизвестная ошибка')
    } finally { setBusy(false) }
  }

  const openEditor = () => {
    setView('editor')
    setNotice('')
    void loadEditor()
    requestAnimationFrame(() => window.scrollTo({ top: 0, behavior: 'smooth' }))
  }

  const beginEdit = (quizId: number, question: Question) => {
    setEditingQuizId(quizId)
    setEditingQuestionId(question.id)
    setDraft({ prompt: question.prompt, options: [...question.options], correct_answer: question.correct_answer || '' })
    setNotice('')
  }

  const saveEdit = async () => {
    if (!draft || editingQuestionId === null) return
    setBusy(true); setError('')
    try {
      const response = await fetch(`/api/questions/${editingQuestionId}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(draft) })
      if (!response.ok) { const body = await response.json(); throw new Error(body.detail || 'Не удалось сохранить вопрос') }
      const updated: Quiz = await response.json()
      setEditorQuizzes((current) => current.map((quiz) => quiz.id === updated.id ? updated : quiz))
      setQuizzes((current) => current.map((quiz) => quiz.id === updated.id ? { ...quiz, status: 'draft' } : quiz))
      setEditingQuestionId(null); setDraft(null)
      setNotice('Правка сохранена в SQLite. Статус опросника: Черновик.')
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Неизвестная ошибка') }
    finally { setBusy(false) }
  }

  const setStatus = async (quizId: number, status: 'draft' | 'ready') => {
    setBusy(true); setError('')
    try {
      const response = await fetch(`/api/quizzes/${quizId}/status`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ status }) })
      if (!response.ok) { const body = await response.json(); throw new Error(body.detail || 'Не удалось сохранить статус') }
      const updated: Quiz = await response.json()
      setEditorQuizzes((current) => current.map((quiz) => quiz.id === updated.id ? updated : quiz))
      setQuizzes((current) => current.map((quiz) => quiz.id === updated.id ? { ...quiz, status } : quiz))
      setNotice(status === 'ready' ? 'Опросник готов к публикации (фактической публикации нет).' : 'Опросник возвращён в черновик.')
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Неизвестная ошибка') }
    finally { setBusy(false) }
  }

  const resetAdaptation = async () => {
    setBusy(true); setError('')
    try {
      const response = await fetch(`/api/topics/${selectedSlug}/adaptation/reset`, { method: 'POST' })
      if (!response.ok) throw new Error('Не удалось сбросить адаптацию')
      setAdaptation(await response.json())
      setNotice('Сложность сброшена. Опросники, правки и старые результаты сохранены.')
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Неизвестная ошибка') }
    finally { setBusy(false) }
  }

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
      setAdaptation(payload.quizzes[0]?.adaptation ?? null)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Неизвестная ошибка')
    } finally {
      setGenerating(false)
    }
  }

  const startQuiz = async (quiz: Quiz) => {
    setBusy(true); setError('')
    try {
      const response = await fetch(`/api/quizzes/${quiz.id}`)
      if (!response.ok) throw new Error('Не удалось открыть игру. Повторите действие.')
      const latest: Quiz = await response.json()
      setActiveQuiz(latest)
      setAdaptation(latest.adaptation)
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Неизвестная ошибка') }
    finally { setBusy(false) }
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
      const payload: Result = await response.json()
      setResult(payload)
      setAdaptation(payload.adaptation)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Неизвестная ошибка')
    }
  }

  return (
    <main>
      <header className="topbar">
        <a className="brand" href="#top" aria-label="Quiz Factory — наверх"><span>QF</span> Quiz Factory</a>
        <nav className="mode-nav" aria-label="Режим"><button className={view === 'player' ? 'active' : ''} onClick={() => { setView('player'); setActiveQuiz(null); setResult(null) }}>Игрок</button><button className={view === 'editor' ? 'active' : ''} onClick={openEditor}>Редактор</button></nav>
        <div className="demo-pill"><i /> Демо · офлайн-снимок</div>
      </header>

      {view === 'player' && <section className="hero" id="top">
        <p className="eyebrow">Фабрика проверяемых историй</p>
        <h1>Тема вошла в тренд.<br /><em>Сыграем?</em></h1>
        <p className="hero-copy">Берём реальные просмотры Wikipedia, связываем каждый вопрос с фактом и собираем пять коротких игр.</p>
        <div className="hero-stats"><b>5 × 3</b><span>пять викторин<br />по три вопроса</span></div>
      </section>}

      <section className="section topics-section" id="topics">
        <div className="section-heading">
          <div><span className="step">01</span><h2>Выберите тему</h2></div>
          {data && <a href={data.source.snapshot_url} target="_blank" rel="noreferrer">{data.source.name} ↗</a>}
        </div>

        {loading && <div className="loading-card">Загружаем сохранённый снимок…</div>}
        {error && <div className="error-card" role="alert"><strong>Этап не завершён</strong><span>{error}</span><button onClick={() => { if (!data) void loadTopics(); else if (view === 'editor') void loadEditor(); else if (!quizzes.length) void generate(); else if (activeQuiz && !result) void submit() }}>Повторить</button></div>}
        {!loading && data?.topics.length === 0 && <div className="empty-card">В снимке пока нет тем.</div>}

        <div className="topic-grid">
          {data?.topics.map((topic) => (
            <button
              className={`topic-card ${selectedSlug === topic.slug ? 'selected' : ''}`}
              key={topic.slug}
              onClick={() => { setSelectedSlug(topic.slug); setQuizzes([]); setEditorQuizzes([]); setAdaptation(null); setActiveQuiz(null); setResult(null); if (view === 'editor') void loadEditor(topic.slug) }}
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
          {view === 'player' && <button className="primary" onClick={() => void generate()} disabled={generating}>
            {generating ? 'Собираем 15 вопросов…' : 'Создать пять викторин'}
          </button>}
          <p className="method-note">Генерация по прозрачным шаблонам из структурированных фактов — без имитации LLM.</p>
        </section>
      )}

      {view === 'editor' && selectedTopic && <section className="section editor-section" id="editor">
        <div className="section-heading"><div><span className="step">03</span><h2>Редактор опросников</h2></div><button className="small-action" onClick={() => void loadEditor()} disabled={busy}>Обновить</button></div>
        <p>Тема: <b>{selectedTopic.title}</b>. Исходный материал и метрика выше. Ссылки на факты и медиа сохраняются при правке.</p>
        {busy && <div className="loading-card">Сохраняем или загружаем…</div>}
        {notice && <p className="success-note" role="status">{notice}</p>}
        {editorQuizzes.length === 0 && !busy && <div className="empty-card">Для этой темы опросники ещё не созданы. <button onClick={() => { setView('player'); void generate() }}>Создать пять опросников</button></div>}
        <div className="editor-list">{editorQuizzes.map((quiz) => <article className="editor-quiz" key={quiz.id}>
          <div className="editor-quiz-head"><div><span className="step">0{quiz.position}</span><h3>{quiz.title}</h3><span className={`status ${quiz.status}`}>{quiz.status === 'ready' ? 'Готов к публикации' : 'Черновик'}</span></div><button disabled={busy} onClick={() => void setStatus(quiz.id, quiz.status === 'ready' ? 'draft' : 'ready')}>{quiz.status === 'ready' ? 'В черновик' : 'Отметить готовым'}</button></div>
          {quiz.questions.map((question, index) => <div className="editor-question" key={question.id}>
            <div className="editor-question-title"><b>{index + 1}. {question.prompt}</b><button onClick={() => beginEdit(quiz.id, question)}>Изменить</button></div>
            <p>Ответ: {question.correct_answer} · {question.mechanism === 'image' ? 'Угадывание по фото' : 'Выбор ответа'}</p>
            <a href={question.fact_source_url} target="_blank" rel="noreferrer">Источник факта ↗</a>
            {question.media && <span> · <a href={question.media.source_url} target="_blank" rel="noreferrer">Фото: {question.media.author}, {question.media.license} ↗</a></span>}
            {editingQuizId === quiz.id && editingQuestionId === question.id && draft && <div className="edit-form">
              <label>Вопрос<input value={draft.prompt} onChange={(event) => setDraft({ ...draft, prompt: event.target.value })} /></label>
              {draft.options.map((option, optionIndex) => <label key={optionIndex}>Вариант {optionIndex + 1}<input value={option} onChange={(event) => { const options = [...draft.options]; const previous = options[optionIndex]; options[optionIndex] = event.target.value; setDraft({ ...draft, options, correct_answer: draft.correct_answer === previous ? event.target.value : draft.correct_answer }) }} /></label>)}
              <label>Правильный ответ<select value={draft.correct_answer} onChange={(event) => setDraft({ ...draft, correct_answer: event.target.value })}>{draft.options.map((option, optionIndex) => <option value={option} key={optionIndex}>{option || `Вариант ${optionIndex + 1}`}</option>)}</select></label>
              <div><button className="primary" disabled={busy} onClick={() => void saveEdit()}>Сохранить правку</button><button onClick={() => { setDraft(null); setEditingQuestionId(null) }}>Отмена</button></div>
            </div>}
          </div>)}
        </article>)}</div>
        <div className="adapt-card"><div><p className="eyebrow">Адаптация темы</p><h3>Вес сложности: {adaptation?.weight ?? 1} / 2</h3><p>{adaptation?.event || 'Исходное значение'} · было {adaptation?.previous_weight ?? 1}, стало {adaptation?.weight ?? 1}.</p><p>{adaptation?.effect || 'Исходный порядок вопросов.'}</p></div><button onClick={() => void resetAdaptation()} disabled={busy}>Сбросить к 1</button></div>
      </section>}

      {view === 'player' && quizzes.length > 0 && (
        <section className="section quiz-section">
          <div className="section-heading"><div><span className="step">03</span><h2>Выберите игру</h2></div><span>{quizzes.length} готово</span></div>
          <div className="quiz-grid">
            {quizzes.map((quiz, index) => (
              <article className="quiz-card" key={quiz.id}>
                <span className="quiz-number">0{index + 1}</span>
                <h3>{quiz.title}</h3><p>{quiz.subtitle}</p>
                <div><span>3 вопроса</span><span>{quiz.questions.some((q) => q.mechanism === 'image') ? 'текст + фото' : 'выбор ответа'}</span><span>{quiz.status === 'ready' ? 'Готов' : 'Черновик'}</span></div>
                <button disabled={busy} onClick={() => void startQuiz(quiz)}>Играть →</button>
              </article>
            ))}
          </div>
        </section>
      )}

      {view === 'player' && activeQuiz && (
        <section className="section play-section" id="play">
          <div className="play-header"><div><p className="eyebrow">Сейчас играем</p><h2>{activeQuiz.title}</h2></div><button onClick={() => setActiveQuiz(null)} aria-label="Закрыть">×</button></div>
          <div className="play-adapt">Вес сложности {result?.adaptation.weight ?? activeQuiz.adaptation.weight}/2 · {result ? `${result.adaptation.event}: ${result.adaptation.previous_weight} → ${result.adaptation.weight}. ${result.adaptation.effect}` : activeQuiz.adaptation.effect}</div>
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

      <footer><span>Quiz Factory · этап 2</span><span>FastAPI · React · SQLite</span></footer>
    </main>
  )
}
