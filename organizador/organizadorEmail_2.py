import os.path
import base64
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from email.header import decode_header
import re
import time

# Escopo para acessar e-mails
SCOPES = ['https://www.googleapis.com/auth/gmail.modify']


# Função para autenticar e conectar ao Gmail API
def authenticate_gmail():
    creds = None
    if os.path.exists('token.json'):
        creds = Credentials.from_authorized_user_file('token.json', SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file('credentials.json', SCOPES)
            creds = flow.run_local_server(port=0)
        with open('token.json', 'w') as token:
            token.write(creds.to_json())
    service = build('gmail', 'v1', credentials=creds)
    return service


# Função para criar uma label, se não existir
def create_label_if_not_exists(service, label_name):
    labels = service.users().labels().list(userId='me').execute().get('labels', [])
    for label in labels:
        if label['name'] == label_name:
            return label['id']
    label = {'name': label_name, 'labelListVisibility': 'labelShow', 'messageListVisibility': 'show'}
    created_label = service.users().labels().create(userId='me', body=label).execute()
    return created_label['id']


# Função para listar e-mails não lidos e organizá-los
def organize_emails(service, limit=None):
    results = service.users().messages().list(userId='me', labelIds=['INBOX', 'UNREAD']).execute()
    messages = results.get('messages', [])

    if not messages:
        print("No new messages.")
    else:
        # Se um limite foi especificado, use-o; caso contrário, processe todos os e-mails
        messages_to_process = messages[:limit] if limit is not None else messages

        for message in messages_to_process:
            msg = service.users().messages().get(userId='me', id=message['id']).execute()

            # Decodificar o remetente
            headers = msg['payload']['headers']
            sender = None
            for header in headers:
                if header['name'] == 'From':
                    sender = header['value']
                    break

            if sender:
                # Extrair apenas o endereço de e-mail de dentro dos <>
                email_address = re.findall(r'<(.+?)>', sender)
                email_address = email_address[0] if email_address else sender  # Se não houver <>, usa o sender como está

                # Extrair o domínio do endereço de e-mail
                domain = re.findall(r'@([A-Za-z0-9.-]+)$', email_address)

                if domain:
                    label_name = domain[0].split('.')[0]

                    # Criar uma label baseada no domínio do remetente
                    label_id = create_label_if_not_exists(service, label_name)

                    # Adicionar a label ao e-mail e remover de UNREAD
                    service.users().messages().modify(
                        userId='me',
                        id=message['id'],
                        body={'addLabelIds': [label_id], 'removeLabelIds': ['UNREAD']}
                    ).execute()

                    print(f"Email from {sender} moved to label '{label_name}'")
                else:
                    print(f"Domain not found for sender: {sender}. Email skipped.")
            else:
                print("No 'From' header found. Email skipped.")

def recheck_unlabeled_emails(service):
    page_token = None  # Token para paginação

    while True:
        # Buscando e-mails que têm apenas a label 'INBOX' e sem outras labels
        results = service.users().messages().list(userId='me', labelIds=['INBOX'], pageToken=page_token).execute()
        messages = results.get('messages', [])

        if not messages:
            print("Nenhum e-mail não categorizado encontrado para revarredura.")
            break
        else:
            print(f"Encontrados {len(messages)} e-mails não categorizados para revarredura.")

            for message in messages:
                msg = service.users().messages().get(userId='me', id=message['id']).execute()
                labels = msg.get('labelIds', [])

                # Verifica se o e-mail está apenas na label 'INBOX' ou sem outras labels
                if 'INBOX' in labels and len(labels) == 1:  # Se o e-mail tem apenas a label 'INBOX'
                    headers = msg['payload']['headers']
                    sender = None
                    for header in headers:
                        if header['name'] == 'From':
                            sender = header['value']
                            break

                    if sender:
                        # Extrai o endereço de e-mail do remetente
                        email_address = re.findall(r'<(.+?)>', sender)
                        email_address = email_address[0] if email_address else sender

                        # Extrai o domínio
                        domain = re.findall(r'@([A-Za-z0-9.-]+)$', email_address)

                        if domain:
                            label_name = domain[0].split('.')[0]
                            print(f"Domain detected: {domain[0]}, Label to apply: {label_name}")

                            # Cria ou obtém o ID da label
                            label_id = create_label_if_not_exists(service, label_name)
                            print(f"Label ID for '{label_name}': {label_id}")

                            if label_id:
                                # Aplica a label ao e-mail
                                try:
                                    response = service.users().messages().modify(
                                        userId='me',
                                        id=message['id'],
                                        body={'addLabelIds': [label_id], 'removeLabelIds': ['INBOX']}
                                    ).execute()

                                    print(f"Response from modify: {response}")

                                    # Verifica se a label foi aplicada com sucesso
                                    if label_id in response.get('labelIds', []):
                                        print(f"E-mail de {sender} movido para a label '{label_name}' durante a revarredura.")
                                    else:
                                        print(f"Falha ao aplicar a label '{label_name}' ao e-mail de {sender}. Resposta: {response}")
                                except Exception as e:
                                    print(f"Erro ao modificar e-mail: {e}")
                            else:
                                print(f"Erro ao criar ou obter a label '{label_name}'")
                        else:
                            print(f"Domínio não encontrado para o remetente: {sender}. E-mail ignorado.")
                    else:
                        print("Cabeçalho 'From' não encontrado. E-mail ignorado.")

            # Atualiza o token de paginação
            page_token = results.get('nextPageToken')
            if not page_token:
                print("Fim da lista de e-mails para revarredura.")
                break




# Função para reorganizar e-mails na pasta Miscellaneous
def reorganize_miscellaneous(service):
    # Obter o ID da label "Miscellaneous", criando-a se necessário
    misc_label_id = create_label_if_not_exists(service, 'Miscellaneous')

    results = service.users().messages().list(userId='me', labelIds=[misc_label_id]).execute()
    messages = results.get('messages', [])

    if not messages:
        print("No emails in Miscellaneous.")
    else:
        for message in messages:
            msg = service.users().messages().get(userId='me', id=message['id']).execute()

            # Decodificar o remetente
            headers = msg['payload']['headers']
            sender = None
            for header in headers:
                if header['name'] == 'From':
                    sender = header['value']
                    break

            if sender:
                # Extrair o endereço de e-mail
                email_address = re.findall(r'<(.+?)>', sender)
                email_address = email_address[0] if email_address else sender

                # Extrair o domínio do endereço de e-mail
                domain = re.findall(r'@([A-Za-z0-9.-]+)$', email_address)

                if domain:
                    label_name = domain[0].split('.')[0]

                    if label_name != 'Miscellaneous':  # Evitar reclassificar para Miscellaneous
                        # Obter o ID da nova label
                        label_id = create_label_if_not_exists(service, label_name)

                        # Adicionar a nova label e remover a de Miscellaneous
                        service.users().messages().modify(
                            userId='me',
                            id=message['id'],
                            body={'addLabelIds': [label_id], 'removeLabelIds': [misc_label_id]}
                        ).execute()

                        print(f"Email from {sender} moved from 'Miscellaneous' to '{label_name}'")
                else:
                    print(f"Domain not found for sender: {sender}. Email skipped.")


# Executar o script
if __name__ == '__main__':
    service = authenticate_gmail()
    reorganize_miscellaneous(service)  # Reorganiza os e-mails na pasta Miscellaneous
    #limit = 300  # Defina o número máximo de e-mails a serem organizados por execução

    while True:
        print("Organizando e-mails não lidos e sem categoria específica...")
        #recheck_unlabeled_emails(service)  # Chama a função para revarredura de e-mails não categorizados
        organize_emails(service)  # Organiza os e-mails não lidos
        print("Aguardando 1 minuto e meio para a próxima execução.")
        time.sleep(90)  # Espera por 1 minuto e meio (90 segundos)
