'use client'

import { ChatMessage } from '@/lib/websocket'
import ReactMarkdown from 'react-markdown'

interface MessageListProps {
  messages: ChatMessage[]
}

export default function MessageList({ messages }: MessageListProps) {
  if (messages.length === 0) {
    return (
      <div className="flex-1 flex items-center justify-center py-8">
        <p className="text-sm text-gray-400 text-center px-4">Type a message below to start.</p>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      {messages.map((message, index) => (
        <MessageBubble key={message.id} message={message} isFirstAssistant={index === 0 && message.role === 'assistant'} />
      ))}
    </div>
  )
}

type MessageWithStreaming = ChatMessage & { streaming?: boolean }

function MessageBubble({ message, isFirstAssistant }: { message: MessageWithStreaming; isFirstAssistant?: boolean }) {
  const isUser = message.role === 'user'
  const isSystem = message.role === 'system'

  if (isSystem) {
    return (
      <div className="text-center py-2">
        <span className="text-xs text-gray-500 bg-gray-100 px-3 py-1 rounded-full">
          {message.content}
        </span>
      </div>
    )
  }

  return (
    <div className={`flex ${isUser ? 'justify-end' : 'justify-start'}`}>
      <div
        className={`max-w-[85%] rounded-lg ${
          isUser
            ? 'bg-primary-600 text-white rounded-br-none px-4 py-2.5'
            : isFirstAssistant
              ? 'bg-gray-50 text-gray-800 rounded-bl-none px-4 py-3 border border-gray-100 shadow-sm'
              : 'bg-gray-100 text-gray-800 rounded-bl-none px-4 py-2.5'
        }`}
      >
        <div className={`prose prose-sm max-w-none ${isUser ? 'prose-invert' : ''} ${isFirstAssistant ? 'text-[15px] leading-snug' : ''}`}>
          <ReactMarkdown>{message.content}</ReactMarkdown>
        </div>

        {/* Sources */}
        {message.sources && message.sources.length > 0 && (
          <div className="mt-2 pt-2 border-t border-gray-200">
            <p className="text-xs text-gray-500 mb-1">Sources:</p>
            <div className="flex flex-wrap gap-1">
              {message.sources.map((source, index) => (
                <span
                  key={index}
                  className="text-xs bg-gray-200 text-gray-600 px-2 py-0.5 rounded"
                >
                  {source.source_name || `Source ${index + 1}`}
                </span>
              ))}
            </div>
          </div>
        )}

        {/* Timestamp */}
        <div className={`text-xs mt-1 ${isUser ? 'text-primary-200' : 'text-gray-400'}`}>
          {formatTime(message.timestamp)}
        </div>
      </div>
    </div>
  )
}

function formatTime(date: Date): string {
  return new Intl.DateTimeFormat('en-US', {
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
  }).format(date)
}
