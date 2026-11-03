"""Separate only the explicit leading reasoning envelope, never arbitrary prose."""


class ReasoningSeparator:
    def __init__(self):
        self.buffer = ''
        self.state = 'prefix'

    def feed(self, fragment):
        self.buffer += fragment
        output = []
        if self.state == 'prefix':
            if '<think>'.startswith(self.buffer):
                return output
            if self.buffer.startswith('<think>'):
                self.buffer = self.buffer[len('<think>'):]
                self.state = 'thinking'
            else:
                self.state = 'content'
        if self.state == 'thinking':
            end = self.buffer.find('</think>')
            if end < 0:
                return output
            output.append(('thinking', self.buffer[:end]))
            self.buffer = self.buffer[end + len('</think>'):]
            self.state = 'content'
        if self.state == 'content' and self.buffer:
            output.append(('content', self.buffer))
            self.buffer = ''
        return output

    def finish(self):
        if self.state == 'thinking' or self.buffer == '<think>':
            from jarvis_hybrid.bridges.ollama import IncompleteResponse
            raise IncompleteResponse('Raționament delimitat, fără răspuns final complet.')
        # A complete answer consisting of a literal '<' is not reasoning.
        pending, self.buffer = self.buffer, ''
        return [('content', pending)] if pending else []


def final_text(text):
    if text.startswith('<think>'):
        end = text.find('</think>')
        return text[end + len('</think>'):] if end >= 0 else ''
    return text
