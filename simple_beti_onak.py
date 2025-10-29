#!/usr/bin/env python3
"""
Simple BETI-ONAK Match Finder
Modular script to get BETI-ONAK handball match information
"""

import requests
from bs4 import BeautifulSoup
import re
from dataclasses import dataclass
from typing import Optional, List


@dataclass
class MatchInfo:
    """Data class to represent match information"""
    team: str
    opponent: Optional[str] = None
    date: Optional[str] = None
    time: Optional[str] = None
    venue: Optional[str] = None
    status: Optional[str] = None
    result: Optional[str] = None
    source_url: Optional[str] = None
    is_home_team: Optional[bool] = None
    
    def is_scheduled(self) -> bool:
        """Check if match has both date and time and is not completed"""
        return (self.date is not None and 
                self.time is not None and 
                not self.is_completed())
    
    def is_completed(self) -> bool:
        """Check if match is completed (has result or finished status)"""
        if self.status:
            status_lower = self.status.lower()
            # Check for completion keywords
            if any(keyword in status_lower for keyword in ['finalizado', 'finalizada', 'terminado', 'terminada', 'acabado', 'acabada']):
                return True
            # Check for pending keywords (these indicate NOT completed)
            if any(keyword in status_lower for keyword in ['pendiente', 'programado', 'scheduled', 'próximo']):
                return False
        
        # Only consider it completed if result looks like a real score (not part of date/time)
        if self.result:
            import re
            # Check if result matches score pattern and doesn't contain date/time indicators
            if re.match(r'^\d{1,2}\s*-\s*\d{1,2}$', self.result) and '/' not in self.result and ':' not in self.result:
                return True
        
        return False


@dataclass
class CombinationInfo:
    """Data class to represent a parameter combination with names"""
    id_categoria: int
    id_competicion: int
    id_value: int
    categoria_name: str
    competicion_name: str
    id_name: str
    
    def get_display_name(self) -> str:
        """Get formatted display name for this combination"""
        return f"{self.categoria_name} - {self.competicion_name} - {self.id_name}"


class WebScraper:
    """Handles web scraping operations"""
    
    def __init__(self, timeout: int = 15):
        self.timeout = timeout
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
        }
    
    def fetch_soup(self, url: str) -> Optional[BeautifulSoup]:
        """
        Fetch webpage and return BeautifulSoup object
        
        Args:
            url: URL to fetch
            
        Returns:
            BeautifulSoup object or None if error
        """
        try:
            response = requests.get(url, headers=self.headers, timeout=self.timeout)
            response.raise_for_status()
            return BeautifulSoup(response.content, 'html.parser')
        except Exception:
            return None
    
    def fetch_page_text(self, url: str) -> Optional[str]:
        """
        Fetch webpage content as text
        
        Args:
            url: URL to fetch
            
        Returns:
            Page text content or None if error
        """
        soup = self.fetch_soup(url)
        return soup.get_text() if soup else None


class MatchParser:
    """Handles parsing of match information from text"""
    
    def __init__(self, search_range: int = 15, venue_keywords: List[str] = None):
        self.search_range = search_range
        self.venue_keywords = venue_keywords or ['DEPORTIVO', 'KIROL', 'POLIDEPORTIVO', 'PABELLON', 'COLEGIO']
        self.date_pattern = r'(\d{1,2}/\d{1,2}/\d{4})'
        self.time_pattern = r'(\d{1,2}:\d{2})'
        # More specific result pattern: should not match dates or times
        self.result_pattern = r'^(\d{1,2}\s*-\s*\d{1,2})$'  # Only match if entire line is a score
        self.status_keywords = ['finalizado', 'finalizada', 'terminado', 'terminada', 'acabado', 'acabada']
        self.pending_keywords = ['pendiente', 'programado', 'scheduled', 'próximo']
    
    def parse_lines(self, text: str) -> List[str]:
        """Parse text into clean lines"""
        return [line.strip() for line in text.split('\n') if line.strip()]
    
    def extract_date(self, text: str) -> Optional[str]:
        """Extract date using configured pattern"""
        match = re.search(self.date_pattern, text)
        return match.group(1) if match else None
    
    def extract_time(self, text: str) -> Optional[str]:
        """Extract time using configured pattern"""
        match = re.search(self.time_pattern, text)
        return match.group(1) if match else None
    
    def is_venue(self, text: str) -> bool:
        """Check if text contains venue keywords"""
        return any(word in text.upper() for word in self.venue_keywords)
    
    def extract_result(self, text: str) -> Optional[str]:
        """Extract match result (score) using configured pattern"""
        match = re.search(self.result_pattern, text)
        return match.group(1) if match else None
    
    def extract_status(self, text: str) -> Optional[str]:
        """Extract match status if it indicates completion or pending"""
        text_lower = text.lower()
        # Check for both completion and pending keywords
        all_keywords = self.status_keywords + self.pending_keywords
        for keyword in all_keywords:
            if keyword in text_lower:
                return text.strip()
        return None
    
    def find_table_headers(self, lines: List[str]) -> dict:
        """Find table header positions for flexible data extraction"""
        headers = {}
        header_keywords = ['EQUIPOS', 'FECHA', 'LUGAR', 'ESTADO']
        
        for i, line in enumerate(lines):
            line_upper = line.upper().strip()
            for keyword in header_keywords:
                if keyword in line_upper:
                    headers[keyword] = i
        
        return headers
    
    def extract_match_info(self, lines: List[str], team_line_index: int) -> MatchInfo:
        """
        Extract match information using table structure and column headers
        
        Args:
            lines: List of text lines
            team_line_index: Index of the line containing the team name
            
        Returns:
            MatchInfo object with extracted data
        """
        team_name = lines[team_line_index]
        match_info = MatchInfo(team=team_name)
        
        # Find table headers to understand the structure
        headers = self.find_table_headers(lines)
        
        # Use table-based extraction if headers are found
        if self.extract_using_table_structure(lines, team_line_index, match_info, headers):
            return match_info
        
        # Fallback to the old method if table structure is not clear
        return self.extract_using_legacy_method(lines, team_line_index, match_info)
    
    def extract_using_table_structure(self, lines: List[str], team_line_index: int, match_info: MatchInfo, headers: dict) -> bool:
        """Extract match info using table column structure"""
        if not headers:
            return False
        
        # Find the VS keyword that indicates the start of match data
        vs_idx = None
        for i in range(max(0, team_line_index - 10), team_line_index):
            if lines[i].strip() == "VS":
                vs_idx = i
                break
        
        if vs_idx is None:
            return False
        
        # The structure is: VS -> team1 -> - -> team2 -> - -> date -> time -> venue -> status
        # Find the match structure and extract data accordingly
        try:
            # Extract opponent and home/away status
            dash_indices = []
            for i in range(vs_idx, min(len(lines), vs_idx + 10)):
                if lines[i].strip() == "-":
                    dash_indices.append(i)
                    if len(dash_indices) >= 2:
                        break
            
            if len(dash_indices) >= 2:
                team1_idx = dash_indices[0] - 1
                team2_idx = dash_indices[0] + 1
                
                team1 = lines[team1_idx].strip() if team1_idx >= 0 else ""
                team2 = lines[team2_idx].strip() if team2_idx < len(lines) else ""
                
                if "BETI-ONAK" in team1 and team2 and "BETI-ONAK" not in team2:
                    match_info.opponent = team2
                    match_info.is_home_team = True
                elif "BETI-ONAK" in team2 and team1 and "BETI-ONAK" not in team1:
                    match_info.opponent = team1
                    match_info.is_home_team = False
                
                # Extract date, time, venue, status from positions after the second dash
                data_start_idx = dash_indices[1] + 1
                
                # Look for date
                for i in range(data_start_idx, min(len(lines), data_start_idx + 5)):
                    potential_date = self.extract_date(lines[i])
                    if potential_date:
                        match_info.date = potential_date
                        break
                
                # Look for time
                for i in range(data_start_idx, min(len(lines), data_start_idx + 5)):
                    potential_time = self.extract_time(lines[i])
                    if potential_time:
                        match_info.time = potential_time
                        break
                
                # Look for venue
                for i in range(data_start_idx, min(len(lines), data_start_idx + 5)):
                    if self.is_venue(lines[i].strip()):
                        match_info.venue = lines[i].strip()
                        break
                
                # Look for status
                for i in range(data_start_idx, min(len(lines), data_start_idx + 5)):
                    potential_status = self.extract_status(lines[i])
                    if potential_status:
                        match_info.status = potential_status
                        break
        
        except (IndexError, AttributeError):
            return False
        
        return True
    
    def extract_using_legacy_method(self, lines: List[str], team_line_index: int, match_info: MatchInfo) -> MatchInfo:
        """Fallback method using the old range-based extraction"""
        # Search around the team line for relevant information
        start_idx = max(0, team_line_index - self.search_range)
        end_idx = min(len(lines), team_line_index + self.search_range)
        
        for i in range(start_idx, end_idx):
            current_line = lines[i]
            
            # Extract date
            if not match_info.date:
                match_info.date = self.extract_date(current_line)
            
            # Extract time
            if not match_info.time:
                match_info.time = self.extract_time(current_line)
            
            # Extract result (score)
            if not match_info.result:
                match_info.result = self.extract_result(current_line)
            
            # Extract status
            if not match_info.status:
                match_info.status = self.extract_status(current_line)
            
            # Extract venue
            if not match_info.venue and self.is_venue(current_line):
                match_info.venue = current_line.strip()
        
        return match_info


class ParameterExtractor:
    """Handles extraction of available parameter values from webpage"""
    
    def __init__(self, scraper: WebScraper):
        self.scraper = scraper
    
    def extract_cascading_parameters(self, base_url: str, fixed_params: dict) -> List[CombinationInfo]:
        """
        Extract parameter combinations by cascading through selects
        
        Args:
            base_url: Base URL for requests
            fixed_params: Fixed parameters to maintain
            
        Returns:
            List of CombinationInfo objects with values and names
        """
        
        # Step 1: Get initial categories from the base page
        initial_url = self._build_url_with_params(base_url, fixed_params)
        soup = self.scraper.fetch_soup(initial_url)
        
        if not soup:
            return []
        
        # Extract categories with names (first relevant select)
        categories = self._extract_select_options_with_names(soup, 3)  # Skip first 3, get 4th
        
        all_combinations = []
        
        # Step 2: For each category, get available competitions
        for category_id, category_name in categories:
            
            # Build URL with this category selected
            category_params = fixed_params.copy()
            category_params['id_categoria'] = str(category_id)
            category_url = self._build_url_with_params(base_url, category_params)
            
            category_soup = self.scraper.fetch_soup(category_url)
            if not category_soup:
                continue
            
            # Extract competitions available for this category
            competitions = self._extract_select_options_with_names(category_soup, 4)  # 5th select
            
            # Step 3: For each competition in this category, get available IDs
            for competition_id, competition_name in competitions:
                # Build URL with category and competition selected
                comp_params = category_params.copy()
                comp_params['id_competicion'] = str(competition_id)
                comp_url = self._build_url_with_params(base_url, comp_params)
                
                comp_soup = self.scraper.fetch_soup(comp_url)
                if not comp_soup:
                    continue
                
                # Extract IDs available for this category+competition
                ids = self._extract_select_options_with_names(comp_soup, 5)  # 6th select
                
                # Add all combinations for this category+competition
                for id_value, id_name in ids:
                    combination = CombinationInfo(
                        id_categoria=category_id,
                        id_competicion=competition_id,
                        id_value=id_value,
                        categoria_name=category_name,
                        competicion_name=competition_name,
                        id_name=id_name
                    )
                    all_combinations.append(combination)
        
        return all_combinations
    

    
    def _extract_select_options_with_names(self, soup: BeautifulSoup, position: int) -> List[tuple[int, str]]:
        """Extract options with their names from select element at specific position"""
        all_selects = soup.find_all('select')
        
        if position >= len(all_selects):
            print(f"⚠️  Select position {position+1} not found (only {len(all_selects)} selects available)")
            return []
        
        select = all_selects[position]
        options = []
        
        for option in select.find_all('option'):
            value = option.get('value')
            text = option.get_text(strip=True)
            if value and value.isdigit() and int(value) > 0 and text:
                options.append((int(value), text))
        
        return options
    
    def _build_url_with_params(self, base_url: str, params: dict) -> str:
        """Build URL with given parameters"""
        query_string = '&'.join([f"{key}={value}" for key, value in params.items()])
        return f"{base_url}?{query_string}"
    



class MatchFinder:
    """Main class to find BETI-ONAK matches"""
    
    def __init__(self, template_url: str):
        self.template_url = template_url
        self.scraper = WebScraper()
        self.parser = MatchParser()
        self.parameter_extractor = ParameterExtractor(self.scraper)
        self.team_identifier = "BETI-ONAK"
        
        # Extract fixed parameters from template URL
        self.fixed_params = self._extract_fixed_params(template_url)
    
    def _extract_fixed_params(self, url: str) -> dict:
        """Extract all parameters from URL except the three we want to iterate"""
        if '?' not in url:
            return {}
        
        params = {}
        query_string = url.split('?', 1)[1]
        
        for param_pair in query_string.split('&'):
            if '=' in param_pair:
                key, value = param_pair.split('=', 1)
                # Keep all parameters except the three we want to iterate
                if key not in ['id_categoria', 'id_competicion', 'id']:
                    params[key] = value
        
        return params
    
    def build_url(self, id_categoria: int, id_competicion: int, id_value: int) -> str:
        """Build URL with specific parameter values, keeping other params fixed"""
        base_url = self.template_url.split('?')[0]
        
        # Start with the three parameters we're iterating
        params = {
            'id_categoria': str(id_categoria),
            'id_competicion': str(id_competicion),
            'id': str(id_value)
        }
        
        # Add all the fixed parameters
        params.update(self.fixed_params)
        
        # Build query string
        query_string = '&'.join([f"{key}={value}" for key, value in params.items()])
        
        return f"{base_url}?{query_string}"
    
    def find_matches(self, id_categoria: int, id_competicion: int, id_value: int) -> List[MatchInfo]:
        """
        Find all BETI-ONAK matches for specific parameters using HTML parsing
        
        Args:
            id_categoria: Category ID
            id_competicion: Competition ID  
            id_value: ID value
            
        Returns:
            List of MatchInfo objects
        """
        url = self.build_url(id_categoria, id_competicion, id_value)
        
        # Fetch page content as soup
        soup = self.scraper.fetch_soup(url)
        if not soup:
            return []
        
        matches = []
        
        # Find all match rows with class "partido"
        match_rows = soup.find_all('tr', class_='partido')

        
        for row in match_rows:
            try:
                # Check if this row contains a BETI-ONAK team
                nombres_equipos = row.find('div', class_='nombres-equipos')
                if not nombres_equipos:
                    continue
                    
                # Get team names from the links
                team_links = nombres_equipos.find_all('a')
                if len(team_links) != 2:
                    continue
                    
                team1 = team_links[0].get_text(strip=True)
                team2 = team_links[1].get_text(strip=True)
                
                # Check if either team contains BETI-ONAK
                if not (self.is_beti_onak_team(team1) or self.is_beti_onak_team(team2)):
                    continue
                    
                # Found a BETI-ONAK match, extract all information
                match_info = self.extract_from_partido_row(row, team1, team2, url)
                if match_info and not match_info.is_completed():
                    matches.append(match_info)
                    
            except Exception as e:
                print(f"⚠️  Error processing match row: {e}")
                continue
        
        return matches
    
    def is_beti_onak_team(self, team_name: str) -> bool:
        """Check if team name contains BETI-ONAK"""
        return self.team_identifier in team_name.upper()
    
    def extract_from_partido_row(self, row, team1: str, team2: str, url: str) -> Optional[MatchInfo]:
        """Extract match information from a tr.partido row"""
        try:
            # Determine opponent and if we're home/away
            if self.is_beti_onak_team(team1):
                beti_team = team1
                opponent = team2
                is_home = True
            else:
                beti_team = team2
                opponent = team1
                is_home = False
            
            # Extract date and time from the td before col-lugar  
            date_str = None
            time_str = None
            
            # Find all td elements in the row
            tds = row.find_all('td')
            for i, td in enumerate(tds):
                # Look for the td with col-lugar class, then get the previous td for date/time
                if 'col-lugar' in td.get('class', []):
                    if i > 0:
                        date_time_td = tds[i-1]
                        date_time_text = date_time_td.get_text(strip=True)
                        
                        # Extract date (format: DD/MM/YYYY)
                        date_match = re.search(r'(\d{1,2}/\d{1,2}/\d{4})', date_time_text)
                        if date_match:
                            date_str = date_match.group(1)
                        
                        # Extract time (format: HH:MM) - look for time after the year
                        time_match = re.search(r'\d{4}(\d{1,2}:\d{2})', date_time_text)
                        if time_match:
                            time_str = time_match.group(1)
                    break
            
            # Extract venue from col-lugar
            venue = None
            for td in tds:
                if 'col-lugar' in td.get('class', []):
                    lugar_span = td.find('span')
                    if lugar_span:
                        venue = lugar_span.get_text(strip=True)
                    break
            
            # Extract status - look for "Pendiente" or similar
            status = "Pendiente"  # Default to pending
            status_tds = row.find_all('td')
            for td in status_tds:
                td_text = td.get_text(strip=True)
                if 'Pendiente' in td_text or 'Finalizado' in td_text:
                    status = td_text
                    break
            
            # Create match info
            match_info = MatchInfo(
                team=beti_team,
                opponent=opponent,
                date=date_str,
                time=time_str,
                venue=venue,
                result=None,  # No result for pending matches
                status=status,
                source_url=url,
                is_home_team=is_home
            )
            
            return match_info
            
        except Exception as e:
            print(f"⚠️  Error extracting from partido row: {e}")
            return None

    def get_all_combinations(self) -> List[CombinationInfo]:
        """
        Get all valid parameter combinations using cascading extraction
        
        Returns:
            List of CombinationInfo objects with values and names
        """
        base_url = self.template_url.split('?')[0]
        return self.parameter_extractor.extract_cascading_parameters(base_url, self.fixed_params)
    
    def find_matches_from_combinations(self, combinations: List[CombinationInfo]) -> List[tuple[CombinationInfo, List[MatchInfo]]]:
        """
        Find all BETI-ONAK matches from a list of parameter combinations
        
        Args:
            combinations: List of CombinationInfo objects
            
        Returns:
            List of tuples containing (combination_info, matches)
        """
        results = []
        
        for combination in combinations:
            matches = self.find_matches(combination.id_categoria, combination.id_competicion, combination.id_value)
            if matches:
                results.append((combination, matches))
        
        return results
    
    def get_scheduled_matches_by_combination(self) -> List[tuple[CombinationInfo, List[MatchInfo]]]:
        """
        Get scheduled matches organized by combination
        
        Returns:
            List of tuples containing (combination_info, scheduled_matches)
        """
        combinations = self.get_all_combinations()
        
        # Limit combinations if too many to avoid overwhelming the server
        max_combinations = 100
        if len(combinations) > max_combinations:
            print(f"⚠️  Too many combinations ({len(combinations)}). Limiting to first {max_combinations}...")
            combinations = combinations[:max_combinations]
        
        all_results = self.find_matches_from_combinations(combinations)
        
        # Filter to only include combinations with scheduled matches
        scheduled_results = []
        total_found = 0
        total_completed = 0
        
        for combination, matches in all_results:
            total_found += len(matches)
            completed_matches = [match for match in matches if match.is_completed()]
            total_completed += len(completed_matches)
            
            scheduled_matches = [match for match in matches if match.is_scheduled()]
            if scheduled_matches:
                scheduled_results.append((combination, scheduled_matches))

        
        return scheduled_results
    



class MatchDisplay:
    """Handles display of match information"""
    
    @staticmethod
    def display_match(match: MatchInfo) -> None:
        """Display a single match"""
        print(f"📅 Fecha: {match.date}")
        print(f"⏰ Hora: {match.time}")

        if match.opponent:
            if match.is_home_team:
                # BETI-ONAK is home, so show BETI-ONAK vs opponent
                print(f"🥅 Partido: {match.team} vs {match.opponent}")
            else:
                # BETI-ONAK is away, so show opponent vs BETI-ONAK
                print(f"🥅 Partido: {match.opponent} vs {match.team}")
        else:
            print(f"🥅 Equipo: {match.team}")

        if match.venue:
            print(f"📍 Sede: {match.venue}")

    
    @classmethod
    def display_matches_by_combination(cls, results: List[tuple[CombinationInfo, List[MatchInfo]]]) -> None:
        """Display matches grouped by combination"""
        for combination, matches in results:
            # Display combination header
            combination_name = combination.get_display_name()
            print(combination_name.upper())
            print("=" * len(combination_name))
            
            # Display matches for this combination
            for match in matches:
                cls.display_match(match)
                print()  # Add spacing between matches
            
            print()  # Add extra spacing between combinations


def main():
    """Main function to run the match finder"""
    # Complete URL with all parameters - the script will keep id_temp, id_territorial etc. fixed
    template_url = "https://resultadosbalonmano.isquad.es/competicion.php?id_superficie=1&seleccion=0&id_temp=2526&id_territorial=31&id_ambito=0"
    
    finder = MatchFinder(template_url)
    
    print("🚀 Starting BETI-ONAK match search with auto-extracted parameters...")
    print("=" * 60)
    
    # Get matches organized by combination
    results = finder.get_scheduled_matches_by_combination()
    
    total_matches = sum(len(matches) for _, matches in results)
    
    print("\n" + "=" * 60)
    print(f"📊 SEARCH COMPLETE - Found {len(results)} combination(s) with {total_matches} upcoming match(es)")
    print("=" * 60)
    print()
    
    if results:
        MatchDisplay.display_matches_by_combination(results)
    else:
        print("😔 No scheduled matches found across all parameter combinations")


if __name__ == "__main__":
    main()